from asyncio import Event
from collections.abc import Callable
import io
import json
import logging
import os
import queue
from queue import Queue
import threading
import time
from typing import Any, Final, List, TypedDict

import requests
from dotenv import load_dotenv

from RateLimiter import RateLimiter

# CONSTANTS
MAX_RESULT: Final[int] = 35_000  # CAN GO UP TO 50_000, but 35k games is plenty enough
MAX_RETRIES: Final[int] = 3
MIN_WORKERS: Final[
    int] = 1  # Minimum of 1 worker threads, but it's gonna be based on the number of core on the user's machine
MAX_REQ_PER_MINUTE: Final[int] = int(180 / 5)  # Limited to 200 req/5 minutes and 100 000k req a day


class LockedValue[T](TypedDict):
    """This class represents a resource that needs to be locked before accessing,
    and therefore has a value and lock property.
    The responsibility of locking the resource before usage is given to the programmer."""
    value: T
    lock: threading.Lock


class SharedResources(TypedDict):
    """This class represents the content that is expected in the shared dictionary that is shared between threads"""
    game_queue: Queue[str]
    fetched_game_queue: Queue[Any]
    rate_limiter: RateLimiter
    exit_event: LockedValue[Event]
    exit_aggregate_event: LockedValue[Event]
    failed_to_fetch_list: LockedValue[io.TextIOWrapper]


def aggregate_details_task(shared_resources: SharedResources):
    """This thread is responsible for collecting the details of the games and writing it to a JSON file for permanent storage"""
    exiting = False
    write_function: Callable

    # The first line shouldn't have a ',' at the front of the line.
    # Instead of executing conditions every time to see if we're adding the comma or not,
    # I decided to have a var taking a function which will be swapped after the first call to the regular version.
    def write_file(file: io.TextIOWrapper, content):
        file.write(",")
        file.write(content)

    def write_first_time_in_file(file: io.TextIOWrapper, content: str):
        nonlocal write_function
        write_function = write_file
        file.write(content)

    write_function = write_first_time_in_file

    with open("games.json", "w") as f:
        f.write("[")
        while True:
            while not shared_resources.get("fetched_game_queue").empty():
                # process and write games to JSON
                write_function(f, json.dumps(shared_resources.get("fetched_game_queue").get()))

            # UPDATE EXITING VAR
            with shared_resources.get("exit_aggregate_event").get("lock"):
                exiting = shared_resources.get("exit_aggregate_event").get("value").is_set()

            # THEN CHECK IF THERE'S WORK LEFT BEFORE EXITING
            if exiting and shared_resources.get("fetched_game_queue").empty():
                f.write("]")
                logging.info(f"Aggregation Thread {threading.current_thread().ident} exiting")
                return


def fetch_details_task(shared_resources: SharedResources):
    """This thread is responsible for fetching the details of a games with the id provided in the work queue"""
    exiting = False
    while True:
        # CHECK IF QUEUE EMPTY
        while not shared_resources.get("game_queue").empty():
            appid = shared_resources.get("game_queue").get()
            logging.info(f"Working on game: [{appid}]")

            url = f"https://store.steampowered.com/api/appdetails?appids={appid}"

            success = False
            return_code = False
            return_reason = ""
            retry = 0

            # FETCH DATA WITH MAX RETRY
            while not success and retry < MAX_RETRIES:
                # rate limit
                while not shared_resources.get("rate_limiter").acquire():
                    time.sleep(1)

                response = requests.get(url)
                return_code = response.status_code
                if return_code != 200:
                    retry = retry + 1
                    return_reason = response.text
                    continue

                success = True
                shared_resources.get("fetched_game_queue").put(response.json())

            # if reached max retry, give up and pass to the next
            if not success:
                with shared_resources.get("failed_to_fetch_list").get("lock"):
                    shared_resources.get("failed_to_fetch_list").get("value").write(f"{appid}, {return_code}" + "\n")
                logging.error(return_reason)

        # UPDATE EXITING VAR
        with shared_resources.get("exit_event").get("lock"):
            exiting = shared_resources.get("exit_event").get("value").is_set()

        # THEN CHECK IF THERE'S WORK LEFT BEFORE EXITING
        if exiting and shared_resources.get("game_queue").empty():
            logging.info(f"Thread {threading.current_thread().ident} exiting")
            return


def main():
    """This thread is responsible for starting the other threads and to provide work for the other threads"""
    failed_to_fetch_file = open("failed_to_fetch_list.txt", "w")

    try:
        print("SteamScraper")

        load_dotenv()

        key = os.getenv("KEY")

        more_data = True
        last_id = None
        retry = 0

        threads: List[threading.Thread] = []
        logging.basicConfig(filename="Logs.txt", level=logging.INFO)

        # SHARED VARS
        shared_resources: SharedResources = {
            "game_queue": queue.Queue(),
            "rate_limiter": RateLimiter(MAX_REQ_PER_MINUTE, MAX_REQ_PER_MINUTE / 60),
            "exit_event": {
                "value": Event(),
                "lock": threading.Lock(),
            },
            "exit_aggregate_event": {
                "value": Event(),
                "lock": threading.Lock(),
            },
            "failed_to_fetch_list": {
                "value": failed_to_fetch_file,
                "lock": threading.Lock(),
            },
            "fetched_game_queue": queue.Queue(),
        }

        # START WORKERS
        for i in range(max(os.cpu_count() - 2, MIN_WORKERS)):
            logging.info(f"Starting thread {i}")
            thread = threading.Thread(target=fetch_details_task, daemon=True, args=[shared_resources])
            threads.append(thread)
            thread.start()

        aggregate_thread = threading.Thread(target=aggregate_details_task, daemon=True, args=[shared_resources])
        aggregate_thread.start()

        logging.info(f"Starting main scrape")
        # FETCH ALL APP ID
        for i in range(1):
            url = f"https://api.steampowered.com/IStoreService/GetAppList/v1?key={key}&max_results={MAX_RESULT}"

            if last_id is not None:
                url = f"{url}&last_id={last_id}"

            # rate limit
            while not shared_resources.get("rate_limiter").acquire():
                time.sleep(1)

            response = requests.get(url)

            # RETRY IF FAILED
            if response.status_code != 200:
                retry = retry + 1

                if retry >= MAX_RETRIES:
                    logging.warning("Max retries reached")
                    break
                continue
            apps = list(response.json().get("response").get("apps"))
            last_id = apps[-1].get("appid")

            # ENQUEUE ALL IDs
            for app in apps:
                shared_resources.get("game_queue").put(app.get("appid"))

        # FLAG THE WORKER THREADS TO EXIT WHEN DONE
        logging.info("Finished to fetch all games")
        with shared_resources.get("exit_event").get("lock"):
            shared_resources.get("exit_event").get("value").set()

        # STOP THREADS
        if not shared_resources.get("game_queue").empty():
            logging.info("Processing remaining games. Please wait...")

        # JOIN THREADS TO CLEANLY STOP THEM
        for thread in threads:
            thread.join()

        # STOP THE AGGREGATION THREAD
        logging.info("Stopping aggregate thread...")
        with shared_resources.get("exit_aggregate_event").get("lock"):
            shared_resources.get("exit_aggregate_event").get("value").set()

        aggregate_thread.join()
    except Exception as e:
        logging.exception(f"Exception occurred: {e}")
    finally:
        failed_to_fetch_file.close()


if __name__ == "__main__":
    main()
