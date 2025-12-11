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
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from RateLimiter import RateLimiter

# CONSTANTS
MAX_RESULT: Final[int] = 5  # CAN GO UP TO 50_000, but 35k games is plenty enough
MAX_RETRIES: Final[int] = 3
MIN_WORKERS: Final[int] = 1  # Minimum of 1 worker threads, but it's gonna be based on the number of core on the user's machine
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
    exit_event: threading.Event
    exit_aggregate_event: threading.Event
    failed_to_fetch_list: LockedValue[io.TextIOWrapper]


def aggregate_details_task(shared_resources: SharedResources):
    """This thread is responsible for collecting the details of the games and writing it to a JSON file for permanent storage"""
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

    with open("games.json", "w", buffering=1) as f:
        f.write("[")
        while True:
            try:
                data = shared_resources["fetched_game_queue"].get(timeout=0.5)

                # process and write games to JSON
                write_function(f, json.dumps(data))
                shared_resources["fetched_game_queue"].task_done()
            except queue.Empty:
                if shared_resources["exit_aggregate_event"].is_set():
                    f.write("]")
                    logging.info(f"Aggregation Thread exiting")

                    break


def fetch_details_task(shared_resources: SharedResources):
    """This thread is responsible for fetching the details of a games with the id provided in the work queue"""

    # Create a session with retries
    session = requests.Session()
    retries = Retry(total=3, backoff_factor=0.5)
    session.mount("https://", HTTPAdapter(max_retries=retries))

    while True:
        # try to get a game id from the queue
        try:
            appid = shared_resources["game_queue"].get(timeout=0.5)
        # if empty, check if we should exit
        except queue.Empty:
            if shared_resources["exit_event"].is_set():
                logging.info(f"Thread exiting")
                break
            continue

        # prepare the request data and acquire a token from the rate limiter
        logging.info(f"Working on game: [{appid}]")
        url = f"https://store.steampowered.com/api/appdetails?appids={appid}"

        while not shared_resources["rate_limiter"].acquire():
            time.sleep(1)

        try:
            response = session.get(url, timeout=(3, 30))

            # if we fail, write it to a file to be handled later
            if response.status_code != 200:
                with shared_resources["failed_to_fetch_list"]["lock"]:
                    shared_resources["failed_to_fetch_list"]["value"].write(f"{appid}, {response.status_code}" + "\n")
                    logging.error(response.reason)
                    continue


            # send data to the queue
            shared_resources["fetched_game_queue"].put(response.json().get(str(appid)))
        except requests.RequestException as e:
            logging.error(f"Failed to fetch game details for {appid}: {e}")
        finally:
            # mark the task as done
            shared_resources["game_queue"].task_done()


def main():
    """This thread is responsible for starting the other threads and to provide work for the other threads"""
    failed_to_fetch_file = open("failed_to_fetch_list.txt", "w", buffering=1)

    try:
        print("SteamScraper")

        load_dotenv()

        key = os.getenv("KEY")

        if key is None:
            raise ValueError("No API key provided")

        last_id = None
        retry = 0

        threads: List[threading.Thread] = []
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s [%(levelname)s] [%(threadName)s] %(message)s",
            handlers=[
                logging.FileHandler("Logs.txt"),
                logging.StreamHandler(),
            ],
        )
        # SHARED VARS
        shared_resources: SharedResources = {
            "game_queue": queue.Queue(),
            "rate_limiter": RateLimiter(MAX_REQ_PER_MINUTE, MAX_REQ_PER_MINUTE / 60),
            "exit_event": threading.Event(),
            "exit_aggregate_event": threading.Event(),
            "failed_to_fetch_list": {
                "value": failed_to_fetch_file,
                "lock": threading.Lock(),
            },
            "fetched_game_queue": queue.Queue(),
        }

        # START WORKERS
        n_workers = max((os.cpu_count() or 2) - 2, MIN_WORKERS)

        for i in range(n_workers):
            logging.info(f"Starting thread {i}")
            thread = threading.Thread(target=fetch_details_task, daemon=True, args=[shared_resources], name=f"Thread-detail-fetcher-{i}")
            threads.append(thread)
            thread.start()

        aggregate_thread = threading.Thread(target=aggregate_details_task, daemon=True, args=[shared_resources], name="Thread-aggregate-details")
        aggregate_thread.start()

        logging.info(f"Starting main scrape")
        # FETCH ALL APP ID
        for i in range(1):
            url = f"https://api.steampowered.com/IStoreService/GetAppList/v1?key={key}&max_results={MAX_RESULT}"

            if last_id is not None:
                url = f"{url}&last_id={last_id}"

            # rate limit
            while not shared_resources["rate_limiter"].acquire():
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
                shared_resources["game_queue"].put(app.get("appid"))

        # FLAG THE WORKER THREADS TO EXIT WHEN DONE
        logging.info("Finished to fetch all games")
        shared_resources["exit_event"].set()

        shared_resources["game_queue"].join()
        # STOP THREADS
        if not shared_resources["game_queue"].empty():
            logging.info("Processing remaining games. Please wait...")

        # JOIN THREADS TO CLEANLY STOP THEM
        for thread in threads:
            thread.join()

        shared_resources["fetched_game_queue"].join()
        # STOP THE AGGREGATION THREAD
        logging.info("Stopping aggregate thread...")
        shared_resources["exit_aggregate_event"].set()

        aggregate_thread.join()
    except Exception as e:
        logging.exception(f"Exception occurred: {e}")
    finally:
        failed_to_fetch_file.close()


if __name__ == "__main__":
    main()
