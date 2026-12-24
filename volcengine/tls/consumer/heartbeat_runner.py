# coding=utf-8
from __future__ import absolute_import
from __future__ import division
from __future__ import print_function

import time
import threading
from typing import List

from readerwriterlock import rwlock

from volcengine.tls.data import ConsumeShard
from volcengine.tls.tls_requests import ConsumerHeartbeatRequest


class HeartbeatRunner:
    def __init__(self, consumer):
        self.consumer = consumer
        self.consumer_config = consumer.consumer_config
        self.tls_service = consumer.tls_service

        self.shards = []
        self._assigned_shards = None

        self.lock = rwlock.RWLockFairD()
        self.working_flag = True
        self._stop_event = threading.Event()

        self.logger = consumer.logger
        self.stats_state = getattr(consumer, "stats_state", None)

    def run(self):
        self.logger.info("HeartbeatRunner for {} starts to work.".format(self.consumer_config.consumer_name))

        while self.working_flag:
            try:
                last_heartbeat_time = time.time()
                self.upload_heartbeat()

                sleep_time = self.consumer_config.heartbeat_interval_in_second - (time.time() - last_heartbeat_time)
                while sleep_time > 0 and self.working_flag:
                    self._stop_event.wait(min(sleep_time, 1))
                    sleep_time = self.consumer_config.heartbeat_interval_in_second - (time.time() - last_heartbeat_time)
            except Exception as e:
                self.logger.error(e)

        self.logger.info("HeartbeatRunner for {} stops.".format(self.consumer_config.consumer_name))

    def get_shards(self):
        with self.lock.gen_rlock():
            shards = self.shards

        return shards

    def set_shards(self, shards: List[ConsumeShard]):
        with self.lock.gen_wlock():
            previous = self._assigned_shards or {}
            assigned = {}
            for shard in shards:
                key = (shard.topic_id, shard.shard_id)
                assignment = previous.get(key)
                if assignment is None:
                    assignment = ConsumeShard(*key)
                assigned[key] = assignment
            # Workers keep this shard object for the lifetime of the assignment.
            self.shards = list(assigned.values())
            self._assigned_shards = assigned

    def can_submit_checkpoint(self, shard: ConsumeShard, *, from_worker: bool = False) -> bool:
        with self.lock.gen_rlock():
            if self._assigned_shards is None:
                return True
            assignment = self._assigned_shards.get((shard.topic_id, shard.shard_id))
            return assignment is not None and (not from_worker or assignment is shard)

    def upload_heartbeat(self):
        req = ConsumerHeartbeatRequest(project_id=self.consumer_config.project_id,
                                       consumer_group_name=self.consumer_config.consumer_group_name,
                                       consumer_name=self.consumer_config.consumer_name)
        stats = self.stats_state
        generation = stats.token() if stats is not None else 0
        try:
            resp = self.tls_service.consumer_heartbeat(req)
        except Exception:
            if stats is not None:
                stats.record_error("heartbeat", token=generation)
                stats.on_heartbeat(success=False, token=generation)
            raise

        if stats is not None:
            stats.on_heartbeat(success=True, token=generation)
        self.set_shards(resp.shards)
