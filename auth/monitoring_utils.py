"""
Monitoring Utilities for Gmail AI Summarizer

Advanced monitoring, analytics, and performance tracking for the self-learning system.
Real-time metrics, user behavior tracking, and learning system analytics.
"""

import time
import json
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional, Callable
from dataclasses import dataclass, asdict, field
from enum import Enum
import asyncio
import redis
import psutil
import numpy as np
from collections import defaultdict, deque
import threading
from contextlib import asynccontextmanager
import hashlib
import os

logger = logging.getLogger(__name__)

class MetricType(Enum):
    """Types of metrics for monitoring"""
    COUNTER = "counter"
    GAUGE = "gauge"
    HISTOGRAM = "histogram"
    TIMER = "timer"

@dataclass
class Metric:
    """Metric data structure"""
    name: str
    type: MetricType
    value: float
    timestamp: datetime
    tags: Dict[str, str] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)

class PerformanceMonitor:
    """
    Advanced performance monitoring with real-time metrics and alerting
    """
    
    def __init__(self, redis_client: redis.Redis):
        self.redis = redis_client
        self.metrics_buffer = deque(maxlen=1000)
        self.alert_handlers = []
        self.is_monitoring = False
        self.monitor_thread = None
        
        # Performance thresholds
        self.thresholds = {
            'response_time_ms': 1000.0,
            'error_rate': 0.05,  # 5%
            'memory_usage_percent': 80.0,
            'cpu_usage_percent': 85.0,
            'cache_hit_rate': 0.7,  # 70%
            'queue_length': 100
        }
        
        # Initialize metrics storage
        self._init_metrics_storage()
    
    def start_monitoring(self) -> None:
        """Start background monitoring"""
        if self.is_monitoring:
            return
        
        self.is_monitoring = True
        self.monitor_thread = threading.Thread(target=self._monitoring_loop, daemon=True)
        self.monitor_thread.start()
        logger.info("Performance monitoring started")
    
    def stop_monitoring(self) -> None:
        """Stop background monitoring"""
        self.is_monitoring = False
        if self.monitor_thread:
            self.monitor_thread.join(timeout=5)
        logger.info("Performance monitoring stopped")
    
    def _monitoring_loop(self) -> None:
        """Background monitoring loop"""
        while self.is_monitoring:
            try:
                # Collect system metrics
                self._collect_system_metrics()
                
                # Process buffered metrics
                self._process_metrics_buffer()
                
                # Check alerts
                self._check_alerts()
                
                # Flush metrics to storage
                self._flush_metrics()
                
                time.sleep(30)  # Run every 30 seconds
                
            except Exception as e:
                logger.error(f"Monitoring loop error: {str(e)}")
                time.sleep(60)  # Longer sleep on error
    
    def _collect_system_metrics(self) -> None:
        """Collect system-level performance metrics"""
        try:
            # CPU usage
            cpu_percent = psutil.cpu_percent(interval=1)
            self.record_metric(
                "system.cpu.usage",
                MetricType.GAUGE,
                cpu_percent,
                tags={"type": "system"}
            )
            
            # Memory usage
            memory = psutil.virtual_memory()
            self.record_metric(
                "system.memory.usage",
                MetricType.GAUGE,
                memory.percent,
                tags={"type": "system"}
            )
            
            # Disk usage
            disk = psutil.disk_usage('/')
            self.record_metric(
                "system.disk.usage",
                MetricType.GAUGE,
                (disk.used / disk.total) * 100,
                tags={"type": "system"}
            )
            
            # Process metrics
            process = psutil.Process()
            self.record_metric(
                "system.process.memory_mb",
                MetricType.GAUGE,
                process.memory_info().rss / 1024 / 1024,
                tags={"type": "system"}
            )
            
            self.record_metric(
                "system.process.threads",
                MetricType.GAUGE,
                process.num_threads(),
                tags={"type": "system"}
            )
            
        except Exception as e:
            logger.warning(f"System metrics collection failed: {str(e)}")
    
    def record_metric(self, name: str, metric_type: MetricType, value: float, tags: Dict[str, str] = None) -> None:
        """
        Record a performance metric
        
        Args:
            name: Metric name
            metric_type: Type of metric
            value: Metric value
            tags: Additional tags for categorization
        """
        try:
            metric = Metric(
                name=name,
                type=metric_type,
                value=value,
                timestamp=datetime.now(),
                tags=tags or {}
            )
            
            self.metrics_buffer.append(metric)
            
            # Check for threshold violations
            self._check_metric_threshold(metric)
            
        except Exception as e:
            logger.warning(f"Metric recording failed: {str(e)}")
    
    @asynccontextmanager
    async def track_performance(self, operation_name: str, tags: Dict[str, str] = None):
        """
        Context manager for tracking operation performance
        
        Args:
            operation_name: Name of the operation being tracked
            tags: Additional tags for categorization
        """
        start_time = time.time()
        start_cpu = psutil.cpu_percent()
        
        try:
            yield
            
            # Record success metrics
            duration_ms = (time.time() - start_time) * 1000
            cpu_delta = psutil.cpu_percent() - start_cpu
            
            self.record_metric(
                f"operation.{operation_name}.duration",
                MetricType.TIMER,
                duration_ms,
                tags={**(tags or {}), "status": "success"}
            )
            
            self.record_metric(
                f"operation.{operation_name}.cpu_usage",
                MetricType.GAUGE,
                cpu_delta,
                tags={**(tags or {}), "status": "success"}
            )
            
        except Exception as e:
            # Record failure metrics
            duration_ms = (time.time() - start_time) * 1000
            
            self.record_metric(
                f"operation.{operation_name}.duration",
                MetricType.TIMER,
                duration_ms,
                tags={**(tags or {}), "status": "error", "error_type": type(e).__name__}
            )
            
            self.record_metric(
                f"operation.{operation_name}.errors",
                MetricType.COUNTER,
                1,
                tags={**(tags or {}), "error_type": type(e).__name__}
            )
            
            raise
    
    def _check_metric_threshold(self, metric: Metric) -> None:
        """Check if metric exceeds threshold and trigger alerts"""
        threshold_key = None
        threshold_value = None
        
        # Map metric names to thresholds
        if "duration" in metric.name and metric.value > self.thresholds['response_time_ms']:
            threshold_key = 'response_time_ms'
            threshold_value = self.thresholds['response_time_ms']
        elif "error_rate" in metric.name and metric.value > self.thresholds['error_rate']:
            threshold_key = 'error_rate'
            threshold_value = self.thresholds['error_rate']
        elif "memory.usage" in metric.name and metric.value > self.thresholds['memory_usage_percent']:
            threshold_key = 'memory_usage_percent'
            threshold_value = self.thresholds['memory_usage_percent']
        elif "cpu.usage" in metric.name and metric.value > self.thresholds['cpu_usage_percent']:
            threshold_key = 'cpu_usage_percent'
            threshold_value = self.thresholds['cpu_usage_percent']
        
        if threshold_key:
            self._trigger_alert(
                f"Threshold exceeded: {metric.name} = {metric.value} > {threshold_value}",
                "warning",
                {
                    'metric_name': metric.name,
                    'metric_value': metric.value,
                    'threshold': threshold_value,
                    'threshold_key': threshold_key,
                    'timestamp': metric.timestamp.isoformat()
                }
            )
    
    def _trigger_alert(self, message: str, level: str, context: Dict[str, Any]) -> None:
        """Trigger an alert to registered handlers"""
        alert = {
            'message': message,
            'level': level,
            'context': context,
            'timestamp': datetime.now().isoformat()
        }
        
        for handler in self.alert_handlers:
            try:
                handler(alert)
            except Exception as e:
                logger.error(f"Alert handler failed: {str(e)}")
    
    def add_alert_handler(self, handler: Callable) -> None:
        """Add alert handler function"""
        self.alert_handlers.append(handler)
    
    def _process_metrics_buffer(self) -> None:
        """Process buffered metrics for aggregation"""
        if not self.metrics_buffer:
            return
        
        # Group metrics by name and tags
        metric_groups = defaultdict(list)
        
        while self.metrics_buffer:
            metric = self.metrics_buffer.popleft()
            group_key = f"{metric.name}:{json.dumps(metric.tags, sort_keys=True)}"
            metric_groups[group_key].append(metric)
        
        # Aggregate and store metrics
        for group_key, metrics in metric_groups.items():
            self._aggregate_and_store_metrics(metrics)
    
    def _aggregate_and_store_metrics(self, metrics: List[Metric]) -> None:
        """Aggregate metrics and store in Redis"""
        if not metrics:
            return
        
        first_metric = metrics[0]
        values = [m.value for m in metrics]
        
        # Calculate aggregations based on metric type
        if first_metric.type == MetricType.COUNTER:
            aggregated_value = sum(values)
        elif first_metric.type == MetricType.GAUGE:
            aggregated_value = np.mean(values)
        elif first_metric.type in [MetricType.TIMER, MetricType.HISTOGRAM]:
            aggregated_value = {
                'count': len(values),
                'mean': np.mean(values),
                'median': np.median(values),
                'p95': np.percentile(values, 95),
                'p99': np.percentile(values, 99),
                'min': np.min(values),
                'max': np.max(values)
            }
        else:
            aggregated_value = np.mean(values)
        
        # Store aggregated metric
        storage_key = f"metrics:{first_metric.name}:{first_metric.timestamp.strftime('%Y%m%d%H%M')}"
        
        storage_data = {
            'name': first_metric.name,
            'type': first_metric.type.value,
            'value': aggregated_value,
            'timestamp': first_metric.timestamp.isoformat(),
            'tags': first_metric.tags,
            'sample_count': len(metrics)
        }
        
        try:
            self.redis.setex(
                storage_key,
                86400,  # 24 hours TTL
                json.dumps(storage_data)
            )
        except Exception as e:
            logger.warning(f"Metric storage failed: {str(e)}")
    
    def _flush_metrics(self) -> None:
        """Flush metrics to persistent storage"""
        # This could be extended to write to time-series databases
        # For now, we rely on Redis with TTL
        pass
    
    def _init_metrics_storage(self) -> None:
        """Initialize metrics storage structure"""
        try:
            # Create metrics index
            self.redis.set("metrics:initialized", datetime.now().isoformat())
        except Exception as e:
            logger.warning(f"Metrics storage initialization failed: {str(e)}")
    
    def _check_alerts(self) -> None:
        """Check for system-wide alerts"""
        try:
            # Check Redis connectivity
            if not self.redis.ping():
                self._trigger_alert("Redis connection lost", "critical", {})
            
            # Check system resources
            memory = psutil.virtual_memory()
            if memory.percent > 90:
                self._trigger_alert(
                    f"High memory usage: {memory.percent}%", 
                    "critical",
                    {'memory_percent': memory.percent}
                )
            
            # Check for metric anomalies (simplified)
            recent_errors = self.get_metric_stats("operation.*.errors", hours=1)
            if recent_errors and recent_errors.get('sum', 0) > 10:
                self._trigger_alert(
                    f"High error rate: {recent_errors['sum']} errors in last hour",
                    "warning",
                    recent_errors
                )
                
        except Exception as e:
            logger.error(f"Alert check failed: {str(e)}")
    
    def get_metric_stats(self, pattern: str, hours: int = 24) -> Dict[str, Any]:
        """
        Get statistics for metrics matching pattern
        
        Args:
            pattern: Metric name pattern
            hours: Time window in hours
            
        Returns:
            Aggregated statistics
        """
        try:
            end_time = datetime.now()
            start_time = end_time - timedelta(hours=hours)
            
            # Get metric keys for time range
            metric_keys = []
            current_time = start_time
            
            while current_time <= end_time:
                time_key = current_time.strftime('%Y%m%d%H%M')
                keys_pattern = f"metrics:{pattern}:{time_key}"
                keys = self.redis.keys(keys_pattern)
                metric_keys.extend(keys)
                current_time += timedelta(minutes=1)
            
            # Aggregate metrics
            values = []
            for key in metric_keys:
                metric_data = self.redis.get(key)
                if metric_data:
                    data = json.loads(metric_data)
                    if isinstance(data['value'], (int, float)):
                        values.append(data['value'])
                    elif isinstance(data['value'], dict) and 'mean' in data['value']:
                        values.append(data['value']['mean'])
            
            if not values:
                return {}
            
            return {
                'count': len(values),
                'mean': np.mean(values),
                'median': np.median(values),
                'std': np.std(values),
                'min': np.min(values),
                'max': np.max(values),
                'sum': np.sum(values)
            }
            
        except Exception as e:
            logger.error(f"Metric stats failed: {str(e)}")
            return {}

class LearningMetrics:
    """
    Advanced learning system metrics and analytics
    """
    
    def __init__(self, redis_client: redis.Redis):
        self.redis = redis_client
    
    async def track_learning_event(self, user_id: str, event_type: str, metadata: Dict[str, Any]) -> None:
        """
        Track learning system event
        
        Args:
            user_id: User identifier
            event_type: Type of learning event
            metadata: Event metadata
        """
        try:
            event = {
                'user_id': user_id,
                'event_type': event_type,
                'timestamp': datetime.now().isoformat(),
                'metadata': metadata
            }
            
            event_key = f"learning_metrics:events:{user_id}:{int(time.time())}"
            
            await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: self.redis.setex(event_key, 604800, json.dumps(event))  # 7 days
            )
            
            # Update aggregated metrics
            await self._update_learning_aggregates(user_id, event_type, metadata)
            
        except Exception as e:
            logger.warning(f"Learning event tracking failed: {str(e)}")
    
    async def _update_learning_aggregates(self, user_id: str, event_type: str, metadata: Dict[str, Any]) -> None:
        """Update aggregated learning metrics"""
        try:
            today = datetime.now().strftime('%Y%m%d')
            
            # Update daily counters
            pipeline = self.redis.pipeline()
            
            # User-level aggregates
            pipeline.hincrby(f"learning_metrics:user:{user_id}:daily", event_type, 1)
            pipeline.expire(f"learning_metrics:user:{user_id}:daily", 86400)
            
            # System-wide aggregates
            pipeline.hincrby(f"learning_metrics:system:daily:{today}", event_type, 1)
            pipeline.expire(f"learning_metrics:system:daily:{today}", 604800)  # 7 days
            
            # Update learning effectiveness metrics
            if event_type in ['summary_edit', 'summary_feedback']:
                confidence_change = metadata.get('confidence_change', 0)
                if confidence_change != 0:
                    pipeline.hincrbyfloat(
                        f"learning_metrics:effectiveness:{user_id}",
                        'total_confidence_change',
                        confidence_change
                    )
                    pipeline.hincrby(
                        f"learning_metrics:effectiveness:{user_id}",
                        'feedback_count',
                        1
                    )
            
            await asyncio.get_event_loop().run_in_executor(None, pipeline.execute)
            
        except Exception as e:
            logger.warning(f"Learning aggregates update failed: {str(e)}")
    
    async def get_learning_effectiveness(self, user_id: str) -> Dict[str, Any]:
        """
        Get learning effectiveness metrics for user
        
        Args:
            user_id: User identifier
            
        Returns:
            Effectiveness metrics
        """
        try:
            key = f"learning_metrics:effectiveness:{user_id}"
            data = await asyncio.get_event_loop().run_in_executor(
                None, lambda: self.redis.hgetall(key)
            )
            
            if not data:
                return {'confidence': 0.5, 'feedback_count': 0}
            
            total_change = float(data.get('total_confidence_change', 0))
            feedback_count = int(data.get('feedback_count', 0))
            
            if feedback_count > 0:
                avg_change = total_change / feedback_count
                # Normalize to 0-1 scale
                confidence = max(0.1, min(0.9, 0.5 + avg_change))
            else:
                confidence = 0.5
            
            return {
                'learning_confidence': confidence,
                'feedback_count': feedback_count,
                'total_confidence_change': total_change
            }
            
        except Exception as e:
            logger.error(f"Learning effectiveness query failed: {str(e)}")
            return {'learning_confidence': 0.5, 'feedback_count': 0}
    
    async def get_system_learning_stats(self, days: int = 7) -> Dict[str, Any]:
        """
        Get system-wide learning statistics
        
        Args:
            days: Number of days to include
            
        Returns:
            System learning statistics
        """
        try:
            end_date = datetime.now()
            start_date = end_date - timedelta(days=days)
            
            daily_stats = []
            current_date = start_date
            
            pipeline = self.redis.pipeline()
            
            while current_date <= end_date:
                date_key = current_date.strftime('%Y%m%d')
                pipeline.hgetall(f"learning_metrics:system:daily:{date_key}")
                current_date += timedelta(days=1)
            
            results = await asyncio.get_event_loop().run_in_executor(None, pipeline.execute)
            
            total_events = 0
            event_types = defaultdict(int)
            
            for daily_data in results:
                for event_type, count_str in daily_data.items():
                    count = int(count_str)
                    total_events += count
                    event_types[event_type] += count
            
            return {
                'period_days': days,
                'total_events': total_events,
                'events_per_day': total_events / days if days > 0 else 0,
                'event_breakdown': dict(event_types),
                'most_common_event': max(event_types.items(), key=lambda x: x[1])[0] if event_types else None
            }
            
        except Exception as e:
            logger.error(f"System learning stats failed: {str(e)}")
            return {}

class UserBehaviorTracker:
    """
    Advanced user behavior tracking and pattern analysis
    """
    
    def __init__(self, redis_client: redis.Redis):
        self.redis = redis_client
    
    async def track_user_behavior(self, user_id: str, behavior_type: str, data: Dict[str, Any]) -> None:
        """
        Track user behavior pattern
        
        Args:
            user_id: User identifier
            behavior_type: Type of behavior
            data: Behavior data
        """
        try:
            behavior_event = {
                'user_id': user_id,
                'behavior_type': behavior_type,
                'timestamp': datetime.now().isoformat(),
                'data': data
            }
            
            # Store individual event
            event_key = f"user_behavior:events:{user_id}:{int(time.time())}"
            await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: self.redis.setex(event_key, 2592000, json.dumps(behavior_event))  # 30 days
            )
            
            # Update behavior patterns
            await self._update_behavior_patterns(user_id, behavior_type, data)
            
        except Exception as e:
            logger.warning(f"User behavior tracking failed: {str(e)}")
    
    async def _update_behavior_patterns(self, user_id: str, behavior_type: str, data: Dict[str, Any]) -> None:
        """Update user behavior patterns"""
        try:
            pattern_key = f"user_behavior:patterns:{user_id}"
            
            pipeline = self.redis.pipeline()
            
            # Update frequency counters
            pipeline.hincrby(f"{pattern_key}:frequency", behavior_type, 1)
            
            # Update timing patterns
            if 'duration' in data:
                pipeline.rpush(f"{pattern_key}:durations:{behavior_type}", data['duration'])
                pipeline.ltrim(f"{pattern_key}:durations:{behavior_type}", 0, 99)  # Keep last 100
            
            # Update preference patterns
            if 'preferences' in data:
                for pref_key, pref_value in data['preferences'].items():
                    pipeline.hset(f"{pattern_key}:preferences", pref_key, json.dumps(pref_value))
            
            # Set expiration
            pipeline.expire(pattern_key, 2592000)  # 30 days
            pipeline.expire(f"{pattern_key}:frequency", 2592000)
            pipeline.expire(f"{pattern_key}:durations:{behavior_type}", 2592000)
            
            await asyncio.get_event_loop().run_in_executor(None, pipeline.execute)
            
        except Exception as e:
            logger.warning(f"Behavior patterns update failed: {str(e)}")
    
    async def get_user_behavior_profile(self, user_id: str) -> Dict[str, Any]:
        """
        Get comprehensive user behavior profile
        
        Args:
            user_id: User identifier
            
        Returns:
            Behavior profile
        """
        try:
            pattern_key = f"user_behavior:patterns:{user_id}"
            
            pipeline = self.redis.pipeline()
            pipeline.hgetall(f"{pattern_key}:frequency")
            pipeline.hgetall(f"{pattern_key}:preferences")
            
            # Get duration patterns
            behavior_types = ['email_read', 'summary_view', 'summary_edit']
            for behavior_type in behavior_types:
                pipeline.lrange(f"{pattern_key}:durations:{behavior_type}", 0, -1)
            
            results = await asyncio.get_event_loop().run_in_executor(None, pipeline.execute)
            
            frequency_data = results[0]
            preference_data = results[1]
            duration_data = results[2:]
            
            profile = {
                'user_id': user_id,
                'behavior_frequency': {
                    k: int(v) for k, v in frequency_data.items()
                },
                'preferences': {
                    k: json.loads(v) for k, v in preference_data.items()
                },
                'duration_patterns': {}
            }
            
            # Calculate duration statistics
            for i, behavior_type in enumerate(behavior_types):
                durations = [float(d) for d in duration_data[i]]
                if durations:
                    profile['duration_patterns'][behavior_type] = {
                        'count': len(durations),
                        'mean': np.mean(durations),
                        'median': np.median(durations),
                        'p95': np.percentile(durations, 95)
                    }
            
            return profile
            
        except Exception as e:
            logger.error(f"Behavior profile query failed: {str(e)}")
            return {'user_id': user_id, 'error': str(e)}
    
    async def detect_behavior_anomalies(self, user_id: str) -> List[Dict[str, Any]]:
        """
        Detect anomalies in user behavior patterns
        
        Args:
            user_id: User identifier
            
        Returns:
            List of detected anomalies
        """
        try:
            profile = await self.get_user_behavior_profile(user_id)
            anomalies = []
            
            # Check for sudden changes in frequency
            recent_events = await self._get_recent_behavior_events(user_id, hours=24)
            historical_avg = await self._get_historical_average(user_id)
            
            for behavior_type, recent_count in recent_events.items():
                historical_count = historical_avg.get(behavior_type, 0)
                
                if historical_count > 0:
                    change_ratio = recent_count / historical_count
                    
                    if change_ratio > 2.0:  # 200% increase
                        anomalies.append({
                            'type': 'frequency_spike',
                            'behavior_type': behavior_type,
                            'recent_count': recent_count,
                            'historical_avg': historical_count,
                            'change_ratio': change_ratio,
                            'severity': 'high' if change_ratio > 5.0 else 'medium'
                        })
                    elif change_ratio < 0.3:  # 70% decrease
                        anomalies.append({
                            'type': 'frequency_drop',
                            'behavior_type': behavior_type,
                            'recent_count': recent_count,
                            'historical_avg': historical_count,
                            'change_ratio': change_ratio,
                            'severity': 'high' if change_ratio < 0.1 else 'medium'
                        })
            
            return anomalies
            
        except Exception as e:
            logger.error(f"Anomaly detection failed: {str(e)}")
            return []
    
    async def _get_recent_behavior_events(self, user_id: str, hours: int) -> Dict[str, int]:
        """Get behavior event counts for recent period"""
        try:
            end_time = time.time()
            start_time = end_time - (hours * 3600)
            
            pattern = f"user_behavior:events:{user_id}:*"
            keys = await asyncio.get_event_loop().run_in_executor(
                None, lambda: self.redis.keys(pattern)
            )
            
            recent_events = defaultdict(int)
            
            for key in keys:
                # Extract timestamp from key
                key_parts = key.split(':')
                if len(key_parts) >= 4:
                    event_time = int(key_parts[3])
                    if start_time <= event_time <= end_time:
                        event_data = await asyncio.get_event_loop().run_in_executor(
                            None, lambda k=key: self.redis.get(k)
                        )
                        if event_data:
                            event = json.loads(event_data)
                            recent_events[event['behavior_type']] += 1
            
            return dict(recent_events)
            
        except Exception as e:
            logger.warning(f"Recent events query failed: {str(e)}")
            return {}
    
    async def _get_historical_average(self, user_id: str) -> Dict[str, float]:
        """Get historical average behavior counts"""
        try:
            profile = await self.get_user_behavior_profile(user_id)
            frequency = profile.get('behavior_frequency', {})
            
            # Simple average over 30 days
            historical_avg = {}
            for behavior_type, total_count in frequency.items():
                historical_avg[behavior_type] = total_count / 30.0
            
            return historical_avg
            
        except Exception as e:
            logger.warning(f"Historical average calculation failed: {str(e)}")
            return {}

# Initialize monitoring components
redis_client = redis.from_url(os.getenv('REDIS_URL', 'redis://localhost:6379'))
performance_monitor = PerformanceMonitor(redis_client)
learning_metrics = LearningMetrics(redis_client)
user_behavior_tracker = UserBehaviorTracker(redis_client)

# Start background monitoring
performance_monitor.start_monitoring()

logger.info("Monitoring utilities initialized successfully")