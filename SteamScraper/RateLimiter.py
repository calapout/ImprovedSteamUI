import threading
from math import floor
from time import time

class RateLimiter:
    def __init__(self, limit: int, rate_per_sec: float):
        self.__lock = threading.Lock()
        self.__counter = limit
        self.__limit = limit
        self.__time_since_last_update = time()
        self.__rate_per_sec = rate_per_sec

    def acquire(self) -> bool:
        with self.__lock:
            # time in sec since last access
            time_elapsed = time() - self.__time_since_last_update

            #  only update if more than the rate was elapsed
            new_counter = min(self.__limit, floor(self.__counter + time_elapsed * self.__rate_per_sec))
            if new_counter > self.__counter:
                self.__counter = new_counter
                self.__time_since_last_update = time()

            if self.__counter > 0:
                self.__counter = self.__counter - 1
                return True

            return False