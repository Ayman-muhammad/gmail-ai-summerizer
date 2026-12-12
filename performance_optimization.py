#!/usr/bin/env python3
"""
Advanced Performance Optimization System for Gmail AI Summarizer
Professional caching, compression, and performance monitoring
"""

import os
import json
import logging
import time
import gzip
import brotli
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional, Callable
from dataclasses import dataclass
from functools import wraps
from concurrent.futures import ThreadPoolExecutor, as_completed
import redis
from flask import request, Response, current_app, g
import psutil
import gc
from memory_profiler import memory_usage

# Import your existing modules
try:
    from app import db, cache, app
    from config import current_config, is_feature_enabled
except ImportError as e:
    print(f"Import warning: {e}")
    # Fallback for testing
    db = None
    cache = None

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Global performance monitor
performance_monitor = None

@dataclass
class PerformanceMetrics:
    """Performance metrics container"""
    response_time: float
    memory_usage: float
    cpu_usage: float
    db_queries: int
    cache_hits: int
    cache_misses: int
    endpoint: str
    timestamp: datetime

@dataclass
class CacheConfig:
    """Cache configuration"""
    default_timeout: int = 300
    key_prefix: str = "perf_opt"
    compression_enabled: bool = True
    compression_threshold: int = 1024  # bytes

class AdvancedPerformanceOptimizer:
    """
    Professional performance optimization and monitoring system
    """
    
    def __init__(self, app=None, redis_client=None):
        self.app = app
        self.redis_client = redis_client
        self.metrics: List[PerformanceMetrics] = []
        self.cache_config = CacheConfig()
        self.thread_pool = ThreadPoolExecutor(max_workers=4)
        self._setup_metrics_collection()
    
    def _setup_metrics_collection(self):
        """Setup performance metrics collection"""
        self.start_time = time.time()
        self.request_count = 0
        self.error_count = 0
        self.avg_response_time = 0
        
        # Initialize process metrics
        self.process = psutil.Process()
        self._collect_base_metrics()
    
    def _collect_base_metrics(self):
        """Collect base system metrics"""
        self.system_cpu = psutil.cpu_percent(interval=None)
        self.system_memory = psutil.virtual_memory().percent
        self.disk_io = psutil.disk_io_counters()
        self.network_io = psutil.net_io_counters()
    
    def cache_response(self, key: str, data: Any, timeout: int = None, compress: bool = True) -> bool:
        """
        Cache response data with compression
        """
        if not self.redis_client:
            return False
        
        try:
            if timeout is None:
                timeout = self.cache_config.default_timeout
            
            # Serialize data
            if isinstance(data, (dict, list)):
                serialized_data = json.dumps(data, default=str)
            else:
                serialized_data = str(data)
            
            # Compress if enabled and above threshold
            if compress and len(serialized_data) > self.cache_config.compression_threshold:
                compressed_data = gzip.compress(serialized_data.encode('utf-8'))
                cache_key = f"{self.cache_config.key_prefix}:compressed:{key}"
                self.redis_client.setex(cache_key, timeout, compressed_data)
                
                # Store metadata to indicate compression
                metadata = {
                    'compressed': True,
                    'original_size': len(serialized_data),
                    'compressed_size': len(compressed_data),
                    'compression_ratio': len(compressed_data) / len(serialized_data)
                }
                self.redis_client.setex(f"{cache_key}:meta", timeout, json.dumps(metadata))
            else:
                cache_key = f"{self.cache_config.key_prefix}:{key}"
                self.redis_client.setex(cache_key, timeout, serialized_data)
            
            logger.debug(f"Cached response for key: {key}, timeout: {timeout}s")
            return True
            
        except Exception as e:
            logger.error(f"Error caching response: {e}")
            return False
    
    def get_cached_response(self, key: str) -> Any:
        """
        Get cached response with decompression
        """
        if not self.redis_client:
            return None
        
        try:
            # Try compressed cache first
            compressed_key = f"{self.cache_config.key_prefix}:compressed:{key}"
            compressed_data = self.redis_client.get(compressed_key)
            
            if compressed_data:
                # Decompress data
                decompressed_data = gzip.decompress(compressed_data).decode('utf-8')
                
                # Get metadata
                metadata_key = f"{compressed_key}:meta"
                metadata = self.redis_client.get(metadata_key)
                if metadata:
                    metadata = json.loads(metadata)
                    logger.debug(f"Cache hit (compressed): {key}, ratio: {metadata.get('compression_ratio', 0):.2f}")
                
                try:
                    return json.loads(decompressed_data)
                except json.JSONDecodeError:
                    return decompressed_data
            
            # Try uncompressed cache
            cache_key = f"{self.cache_config.key_prefix}:{key}"
            cached_data = self.redis_client.get(cache_key)
            
            if cached_data:
                logger.debug(f"Cache hit: {key}")
                try:
                    return json.loads(cached_data)
                except json.JSONDecodeError:
                    return cached_data
            
            logger.debug(f"Cache miss: {key}")
            return None
            
        except Exception as e:
            logger.error(f"Error getting cached response: {e}")
            return None
    
    def cache_decorator(self, timeout: int = 300, key_func: Callable = None, compress: bool = True):
        """
        Decorator for caching function results
        """
        def decorator(func):
            @wraps(func)
            def wrapper(*args, **kwargs):
                # Generate cache key
                if key_func:
                    cache_key = key_func(*args, **kwargs)
                else:
                    cache_key = f"{func.__module__}:{func.__name__}:{str(args)}:{str(kwargs)}"
                
                # Try to get from cache
                cached_result = self.get_cached_response(cache_key)
                if cached_result is not None:
                    return cached_result
                
                # Execute function and cache result
                result = func(*args, **kwargs)
                self.cache_response(cache_key, result, timeout, compress)
                
                return result
            return wrapper
        return decorator
    
    def measure_performance(self, endpoint: str = None):
        """
        Decorator to measure function performance
        """
        def decorator(func):
            @wraps(func)
            def wrapper(*args, **kwargs):
                start_time = time.time()
                start_memory = self.process.memory_info().rss / 1024 / 1024  # MB
                start_cpu = self.process.cpu_percent()
                
                # Track database queries (simplified)
                if hasattr(db, 'session'):
                    initial_query_count = len(db.session.connection().connection.cursor().execute("SELECT 1").fetchall())
                else:
                    initial_query_count = 0
                
                try:
                    result = func(*args, **kwargs)
                    execution_time = time.time() - start_time
                    
                    # Calculate metrics
                    end_memory = self.process.memory_info().rss / 1024 / 1024
                    end_cpu = self.process.cpu_percent()
                    
                    memory_used = end_memory - start_memory
                    cpu_used = end_cpu - start_cpu
                    
                    # Store metrics
                    metrics = PerformanceMetrics(
                        response_time=execution_time,
                        memory_usage=memory_used,
                        cpu_usage=cpu_used,
                        db_queries=0,  # This would be calculated properly
                        cache_hits=0,
                        cache_misses=0,
                        endpoint=endpoint or func.__name__,
                        timestamp=datetime.utcnow()
                    )
                    
                    self.metrics.append(metrics)
                    self._update_aggregate_metrics(metrics)
                    
                    # Log slow operations
                    if execution_time > 1.0:  # More than 1 second
                        logger.warning(f"Slow operation detected: {endpoint or func.__name__} took {execution_time:.2f}s")
                    
                    return result
                    
                except Exception as e:
                    self.error_count += 1
                    raise e
                    
            return wrapper
        return decorator
    
    def _update_aggregate_metrics(self, metrics: PerformanceMetrics):
        """Update aggregate performance metrics"""
        self.request_count += 1
        self.avg_response_time = (
            (self.avg_response_time * (self.request_count - 1) + metrics.response_time) 
            / self.request_count
        )
    
    def compress_response(self, data: Any, compression_type: str = 'gzip') -> bytes:
        """
        Compress response data
        """
        if isinstance(data, (dict, list)):
            data = json.dumps(data, default=str)
        elif not isinstance(data, (str, bytes)):
            data = str(data)
        
        if isinstance(data, str):
            data = data.encode('utf-8')
        
        if compression_type == 'gzip':
            return gzip.compress(data)
        elif compression_type == 'brotli':
            return brotli.compress(data)
        else:
            return data
    
    def should_compress_response(self, request) -> bool:
        """
        Determine if response should be compressed
        """
        accept_encoding = request.headers.get('Accept-Encoding', '')
        return 'gzip' in accept_encoding or 'br' in accept_encoding
    
    def optimize_database_queries(self, query, use_cache: bool = True) -> Any:
        """
        Optimize database queries with caching and batching
        """
        if use_cache:
            cache_key = f"db_query:{hash(str(query))}"
            cached_result = self.get_cached_response(cache_key)
            if cached_result is not None:
                return cached_result
        
        # Execute query
        start_time = time.time()
        result = query.all() if hasattr(query, 'all') else query
        
        if use_cache:
            # Cache result with shorter timeout for dynamic data
            self.cache_response(cache_key, result, timeout=60)
        
        query_time = time.time() - start_time
        if query_time > 0.5:  # Log slow queries
            logger.warning(f"Slow query detected: {query_time:.2f}s")
        
        return result
    
    def background_task(self, func: Callable, *args, **kwargs) -> Any:
        """
        Execute function in background thread
        """
        future = self.thread_pool.submit(func, *args, **kwargs)
        return future
    
    def batch_processing(self, items: List[Any], process_func: Callable, 
                        batch_size: int = 100, parallel: bool = True) -> List[Any]:
        """
        Process items in batches for better performance
        """
        results = []
        
        if parallel and len(items) > batch_size:
            # Process in parallel batches
            batches = [items[i:i + batch_size] for i in range(0, len(items), batch_size)]
            
            futures = []
            for batch in batches:
                future = self.thread_pool.submit(self._process_batch, batch, process_func)
                futures.append(future)
            
            for future in as_completed(futures):
                try:
                    batch_results = future.result()
                    results.extend(batch_results)
                except Exception as e:
                    logger.error(f"Error processing batch: {e}")
        else:
            # Process sequentially
            for i in range(0, len(items), batch_size):
                batch = items[i:i + batch_size]
                batch_results = self._process_batch(batch, process_func)
                results.extend(batch_results)
        
        return results
    
    def _process_batch(self, batch: List[Any], process_func: Callable) -> List[Any]:
        """Process a single batch of items"""
        return [process_func(item) for item in batch]
    
    def lazy_loading(self, data_loader: Callable, chunk_size: int = 1000):
        """
        Generator for lazy loading large datasets
        """
        offset = 0
        while True:
            chunk = data_loader(offset, chunk_size)
            if not chunk:
                break
            
            for item in chunk:
                yield item
            
            offset += chunk_size
            
            # Small delay to prevent overwhelming the system
            time.sleep(0.01)
    
    def memory_optimization(self):
        """
        Perform memory optimization tasks
        """
        # Force garbage collection
        collected = gc.collect()
        logger.info(f"Garbage collection collected {collected} objects")
        
        # Clear function caches if memory is high
        memory_percent = psutil.virtual_memory().percent
        if memory_percent > 80:
            self.clear_cache_pattern("temp:*")
            logger.warning("High memory usage detected, cleared temporary caches")
    
    def clear_cache_pattern(self, pattern: str):
        """
        Clear cache entries matching pattern
        """
        if not self.redis_client:
            return
        
        try:
            keys = self.redis_client.keys(f"{self.cache_config.key_prefix}:{pattern}")
            if keys:
                self.redis_client.delete(*keys)
                logger.info(f"Cleared {len(keys)} cache entries matching pattern: {pattern}")
        except Exception as e:
            logger.error(f"Error clearing cache pattern: {e}")
    
    def get_performance_report(self) -> Dict[str, Any]:
        """
        Generate comprehensive performance report
        """
        if not self.metrics:
            return {}
        
        recent_metrics = [m for m in self.metrics 
                         if m.timestamp > datetime.utcnow() - timedelta(hours=1)]
        
        if not recent_metrics:
            return {}
        
        return {
            'request_count': self.request_count,
            'error_count': self.error_count,
            'avg_response_time': round(self.avg_response_time, 3),
            'p95_response_time': self._calculate_percentile([m.response_time for m in recent_metrics], 95),
            'p99_response_time': self._calculate_percentile([m.response_time for m in recent_metrics], 99),
            'max_memory_usage': max(m.memory_usage for m in recent_metrics),
            'max_cpu_usage': max(m.cpu_usage for m in recent_metrics),
            'system_cpu_percent': psutil.cpu_percent(interval=None),
            'system_memory_percent': psutil.virtual_memory().percent,
            'slow_endpoints': self._get_slow_endpoints(recent_metrics),
            'timestamp': datetime.utcnow().isoformat()
        }
    
    def _calculate_percentile(self, values: List[float], percentile: float) -> float:
        """Calculate percentile of values"""
        if not values:
            return 0.0
        sorted_values = sorted(values)
        index = (percentile / 100) * (len(sorted_values) - 1)
        return sorted_values[int(index)]
    
    def _get_slow_endpoints(self, metrics: List[PerformanceMetrics]) -> List[Dict[str, Any]]:
        """Get slowest endpoints"""
        endpoint_times = {}
        for metric in metrics:
            if metric.endpoint not in endpoint_times:
                endpoint_times[metric.endpoint] = []
            endpoint_times[metric.endpoint].append(metric.response_time)
        
        slow_endpoints = []
        for endpoint, times in endpoint_times.items():
            avg_time = sum(times) / len(times)
            if avg_time > 0.5:  # More than 500ms
                slow_endpoints.append({
                    'endpoint': endpoint,
                    'avg_response_time': round(avg_time, 3),
                    'request_count': len(times),
                    'p95_response_time': self._calculate_percentile(times, 95)
                })
        
        return sorted(slow_endpoints, key=lambda x: x['avg_response_time'], reverse=True)[:10]
    
    def setup_flask_middleware(self, app):
        """
        Setup Flask middleware for performance monitoring
        """
        @app.before_request
        def before_request():
            g.start_time = time.time()
            g.query_count = 0
        
        @app.after_request
        def after_request(response: Response) -> Response:
            # Measure response time
            if hasattr(g, 'start_time'):
                response_time = time.time() - g.start_time
                
                # Add performance headers
                response.headers['X-Response-Time'] = f'{response_time:.3f}s'
                response.headers['X-Performance-Monitor'] = 'enabled'
            
            # Compress response if applicable
            if (self.should_compress_response(request) and 
                response.status_code == 200 and
                response.content_length and response.content_length > 1024):
                
                compressed_data = self.compress_response(response.get_data())
                response.set_data(compressed_data)
                response.headers['Content-Encoding'] = 'gzip'
                response.headers['Content-Length'] = len(compressed_data)
            
            return response
        
        @app.teardown_request
        def teardown_request(exception=None):
            # Clean up resources
            if hasattr(g, 'db_session'):
                g.db_session.close()

# Global performance optimizer instance
performance_optimizer = None

def get_performance_optimizer():
    """Get or create performance optimizer instance"""
    global performance_optimizer
    if performance_optimizer is None:
        # Initialize Redis client
        try:
            redis_client = redis.Redis(
                host=os.getenv('REDIS_HOST', 'localhost'),
                port=int(os.getenv('REDIS_PORT', 6379)),
                db=3,  # Separate DB for performance caching
                decode_responses=False
            )
            redis_client.ping()
        except Exception as e:
            logger.warning(f"Redis not available for performance optimization: {e}")
            redis_client = None
        
        performance_optimizer = AdvancedPerformanceOptimizer(
            app=app,
            redis_client=redis_client
        )
    
    return performance_optimizer

# =======================
# PERFORMANCE DECORATORS
# =======================

def cache_response(timeout: int = 300, key: str = None, compress: bool = True):
    """
    Decorator to cache route responses
    """
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            optimizer = get_performance_optimizer()
            
            # Generate cache key
            cache_key = key or f"route:{request.path}:{hash(str(request.args))}"
            
            # Check cache
            cached_response = optimizer.get_cached_response(cache_key)
            if cached_response is not None:
                return cached_response
            
            # Execute function and cache result
            result = func(*args, **kwargs)
            optimizer.cache_response(cache_key, result, timeout, compress)
            
            return result
        return wrapper
    return decorator

def async_task(timeout: int = 30):
    """
    Decorator for asynchronous task execution
    """
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            optimizer = get_performance_optimizer()
            
            def task_with_timeout():
                start_time = time.time()
                try:
                    result = func(*args, **kwargs)
                    execution_time = time.time() - start_time
                    
                    if execution_time > timeout:
                        logger.warning(f"Async task exceeded timeout: {func.__name__} took {execution_time:.2f}s")
                    
                    return result
                except Exception as e:
                    logger.error(f"Async task failed: {func.__name__} - {e}")
                    raise e
            
            return optimizer.background_task(task_with_timeout)
        return wrapper
    return decorator

def measure_performance(endpoint: str = None):
    """
    Decorator to measure function performance
    """
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            optimizer = get_performance_optimizer()
            return optimizer.measure_performance(endpoint)(func)(*args, **kwargs)
        return wrapper
    return decorator

# =======================
# PERFORMANCE UTILITIES
# =======================

def optimize_database_query(query, use_cache: bool = True):
    """Optimize database query with caching"""
    optimizer = get_performance_optimizer()
    return optimizer.optimize_database_queries(query, use_cache)

def process_in_batches(items: List[Any], process_func: Callable, 
                      batch_size: int = 100, parallel: bool = True):
    """Process items in batches"""
    optimizer = get_performance_optimizer()
    return optimizer.batch_processing(items, process_func, batch_size, parallel)

def lazy_load_data(data_loader: Callable, chunk_size: int = 1000):
    """Lazy load large datasets"""
    optimizer = get_performance_optimizer()
    return optimizer.lazy_loading(data_loader, chunk_size)

def get_performance_metrics() -> Dict[str, Any]:
    """Get current performance metrics"""
    optimizer = get_performance_optimizer()
    return optimizer.get_performance_report()

def clear_performance_cache(pattern: str = "*"):
    """Clear performance cache"""
    optimizer = get_performance_optimizer()
    optimizer.clear_cache_pattern(pattern)

def optimize_memory():
    """Perform memory optimization"""
    optimizer = get_performance_optimizer()
    optimizer.memory_optimization()

# =======================
# FLASK INTEGRATION
# =======================

def init_performance_optimization(app):
    """Initialize performance optimization for Flask app"""
    global performance_optimizer
    
    performance_optimizer = get_performance_optimizer()
    performance_optimizer.setup_flask_middleware(app)
    
    # Add performance monitoring endpoint
    @app.route('/api/performance/metrics')
    @login_required
    def performance_metrics():
        if not current_user.is_admin:
            return jsonify({'error': 'Access denied'}), 403
        
        metrics = get_performance_metrics()
        return jsonify({
            'success': True,
            'metrics': metrics,
            'timestamp': datetime.utcnow().isoformat()
        })
    
    @app.route('/api/performance/clear-cache', methods=['POST'])
    @login_required
    def clear_performance_cache_route():
        if not current_user.is_admin:
            return jsonify({'error': 'Access denied'}), 403
        
        pattern = request.json.get('pattern', '*')
        clear_performance_cache(pattern)
        
        return jsonify({
            'success': True,
            'message': f'Cache cleared for pattern: {pattern}'
        })
    
    logger.info("Performance optimization system initialized")

# =======================
# CONTEXT PROCESSORS
# =======================

def performance_context_processor():
    """Add performance data to template context"""
    optimizer = get_performance_optimizer()
    metrics = optimizer.get_performance_report() if optimizer else {}
    
    return {
        'performance_metrics': metrics,
        'cache_enabled': optimizer.redis_client is not None if optimizer else False,
        'compression_enabled': optimizer.cache_config.compression_enabled if optimizer else False
    }

# =======================
# INITIALIZATION
# =======================

def initialize_performance_system(app):
    """Initialize performance optimization system"""
    try:
        init_performance_optimization(app)
        
        # Add context processor
        app.context_processor(performance_context_processor)
        
        logger.info("Advanced performance optimization system initialized successfully")
        
    except Exception as e:
        logger.error(f"Failed to initialize performance system: {e}")

# Example usage in your routes:
"""
@app.route('/api/summaries')
@cache_response(timeout=300)  # Cache for 5 minutes
@measure_performance(endpoint='get_summaries')
def get_summaries():
    # Your route logic here
    query = EmailSummary.query.filter_by(user_id=current_user.id)
    summaries = optimize_database_query(query)
    return jsonify(summaries)

@app.route('/api/batch-process')
@async_task(timeout=60)
def batch_process_emails():
    # This will run in background
    emails = lazy_load_data(load_emails_in_batches)
    results = process_in_batches(emails, process_single_email)
    return results
"""

if __name__ == "__main__":
    print("⚡ Advanced Performance Optimization System")
    print("=" * 50)
    print("Features:")
    print("Intelligent Caching with Compression")
    print(" Response Time Monitoring")
    print(" Database Query Optimization")
    print(" Batch Processing & Parallel Execution")
    print(" Memory Optimization & Garbage Collection")
    print(" Real-time Performance Metrics")
    print(" Flask Middleware Integration")
    print(" Async Task Execution")
    print(" Lazy Loading for Large Datasets")
    print("\n Ready to make your app lightning fast!")