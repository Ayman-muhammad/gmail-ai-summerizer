"""
Storage Utilities for Gmail AI Summarizer

Advanced storage management with caching, rate limiting, and batch processing
for high-performance email processing and self-learning system.
"""

import redis
import json
import pickle
import zlib
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional, Union, Tuple
import logging
import asyncio
from contextlib import asynccontextmanager
import time
from dataclasses import dataclass, asdict
from enum import Enum
import hashlib
import os
from concurrent.futures import ThreadPoolExecutor

logger = logging.getLogger(__name__)

class CacheTier(Enum):
    """Cache tier definitions for different data types"""
    VOLATILE = "volatile"      # Short-lived, frequently accessed
    SESSION = "session"        # User session data
    PERSISTENT = "persistent"  # Long-lived, important data
    BULK = "bulk"              # Large datasets

@dataclass
class CacheConfig:
    """Cache configuration for different data types"""
    tier: CacheTier
    ttl: int  # Time to live in seconds
    compression: bool = True
    serialize: bool = True

class CacheManager:
    """
    Advanced cache manager with compression, serialization, and tiered storage
    """
    
    def __init__(self, redis_client: redis.Redis):
        self.redis = redis_client
        self.executor = ThreadPoolExecutor(max_workers=4)
        
        # Cache configurations for different data types
        self.cache_configs = {
            # Email data cache
            'email_raw': CacheConfig(tier=CacheTier.VOLATILE, ttl=3600, compression=True, serialize=True),
            'email_processed': CacheConfig(tier=CacheTier.SESSION, ttl=7200, compression=True, serialize=True),
            'email_summary': CacheConfig(tier=CacheTier.PERSISTENT, ttl=86400, compression=True, serialize=True),
            
            # AI responses cache
            'ai_summary': CacheConfig(tier=CacheTier.PERSISTENT, ttl=86400, compression=True, serialize=True),
            'ai_entities': CacheConfig(tier=CacheTier.PERSISTENT, ttl=172800, compression=True, serialize=True),
            'ai_classification': CacheConfig(tier=CacheTier.PERSISTENT, ttl=43200, compression=True, serialize=True),
            'ai_embeddings': CacheConfig(tier=CacheTier.PERSISTENT, ttl=259200, compression=True, serialize=True),
            
            # User data cache
            'user_profile': CacheConfig(tier=CacheTier.SESSION, ttl=1800, compression=True, serialize=True),
            'user_preferences': CacheConfig(tier=CacheTier.PERSISTENT, ttl=3600, compression=True, serialize=True),
            'learning_profile': CacheConfig(tier=CacheTier.PERSISTENT, ttl=1800, compression=True, serialize=True),
            
            # System cache
            'rate_limit': CacheConfig(tier=CacheTier.VOLATILE, ttl=3600, compression=False, serialize=False),
            'session_data': CacheConfig(tier=CacheTier.SESSION, ttl=1800, compression=True, serialize=True),
            'api_tokens': CacheConfig(tier=CacheTier.VOLATILE, ttl=300, compression=False, serialize=True),
        }
    
    async def get(self, key: str, data_type: str = None) -> Any:
        """
        Get cached data with automatic deserialization and decompression
        
        Args:
            key: Cache key
            data_type: Type of data for configuration lookup
            
        Returns:
            Cached data or None
        """
        try:
            cache_key = self._build_cache_key(key, data_type)
            config = self._get_cache_config(data_type)
            
            # Get raw data from Redis
            raw_data = await asyncio.get_event_loop().run_in_executor(
                None, lambda: self.redis.get(cache_key)
            )
            
            if not raw_data:
                return None
            
            # Process data based on configuration
            data = await self._deserialize_data(raw_data, config)
            
            logger.debug(f"Cache hit for key: {cache_key}")
            return data
            
        except Exception as e:
            logger.warning(f"Cache get failed for key {key}: {str(e)}")
            return None
    
    async def set(self, key: str, data: Any, data_type: str = None, custom_ttl: int = None) -> bool:
        """
        Set cached data with automatic serialization and compression
        
        Args:
            key: Cache key
            data: Data to cache
            data_type: Type of data for configuration lookup
            custom_ttl: Custom TTL override
            
        Returns:
            Success status
        """
        try:
            cache_key = self._build_cache_key(key, data_type)
            config = self._get_cache_config(data_type)
            ttl = custom_ttl or config.ttl
            
            # Process data based on configuration
            processed_data = await self._serialize_data(data, config)
            
            # Store in Redis
            result = await asyncio.get_event_loop().run_in_executor(
                None, lambda: self.redis.setex(cache_key, ttl, processed_data)
            )
            
            if result:
                logger.debug(f"Cache set for key: {cache_key} (TTL: {ttl}s)")
                return True
            return False
            
        except Exception as e:
            logger.warning(f"Cache set failed for key {key}: {str(e)}")
            return False
    
    async def delete(self, key: str, data_type: str = None) -> bool:
        """
        Delete cached data
        
        Args:
            key: Cache key
            data_type: Type of data for configuration lookup
            
        Returns:
            Success status
        """
        try:
            cache_key = self._build_cache_key(key, data_type)
            result = await asyncio.get_event_loop().run_in_executor(
                None, lambda: self.redis.delete(cache_key)
            )
            
            logger.debug(f"Cache delete for key: {cache_key}")
            return result > 0
            
        except Exception as e:
            logger.warning(f"Cache delete failed for key {key}: {str(e)}")
            return False
    
    async def exists(self, key: str, data_type: str = None) -> bool:
        """
        Check if cached data exists
        
        Args:
            key: Cache key
            data_type: Type of data for configuration lookup
            
        Returns:
            Existence status
        """
        try:
            cache_key = self._build_cache_key(key, data_type)
            exists = await asyncio.get_event_loop().run_in_executor(
                None, lambda: self.redis.exists(cache_key)
            )
            return exists
            
        except Exception as e:
            logger.warning(f"Cache exists check failed for key {key}: {str(e)}")
            return False
    
    async def get_many(self, keys: List[str], data_type: str = None) -> Dict[str, Any]:
        """
        Get multiple cached items
        
        Args:
            keys: List of cache keys
            data_type: Type of data for configuration lookup
            
        Returns:
            Dictionary of key-value pairs
        """
        try:
            cache_keys = [self._build_cache_key(key, data_type) for key in keys]
            config = self._get_cache_config(data_type)
            
            # Get multiple keys in one call
            raw_data_list = await asyncio.get_event_loop().run_in_executor(
                None, lambda: self.redis.mget(cache_keys)
            )
            
            results = {}
            for i, raw_data in enumerate(raw_data_list):
                if raw_data is not None:
                    data = await self._deserialize_data(raw_data, config)
                    results[keys[i]] = data
            
            logger.debug(f"Cache multi-get for {len(keys)} keys, found {len(results)}")
            return results
            
        except Exception as e:
            logger.warning(f"Cache multi-get failed: {str(e)}")
            return {}
    
    async def set_many(self, data_dict: Dict[str, Any], data_type: str = None, custom_ttl: int = None) -> bool:
        """
        Set multiple cached items
        
        Args:
            data_dict: Dictionary of key-value pairs
            data_type: Type of data for configuration lookup
            custom_ttl: Custom TTL override
            
        Returns:
            Success status
        """
        try:
            if not data_dict:
                return True
            
            config = self._get_cache_config(data_type)
            ttl = custom_ttl or config.ttl
            pipeline = self.redis.pipeline()
            
            for key, data in data_dict.items():
                cache_key = self._build_cache_key(key, data_type)
                processed_data = await self._serialize_data(data, config)
                pipeline.setex(cache_key, ttl, processed_data)
            
            results = await asyncio.get_event_loop().run_in_executor(None, pipeline.execute)
            success = all(results)
            
            logger.debug(f"Cache multi-set for {len(data_dict)} keys, success: {success}")
            return success
            
        except Exception as e:
            logger.warning(f"Cache multi-set failed: {str(e)}")
            return False
    
    async def clear_pattern(self, pattern: str) -> int:
        """
        Clear cache entries matching pattern
        
        Args:
            pattern: Redis pattern to match
            
        Returns:
            Number of keys deleted
        """
        try:
            keys = await asyncio.get_event_loop().run_in_executor(
                None, lambda: self.redis.keys(pattern)
            )
            
            if keys:
                deleted = await asyncio.get_event_loop().run_in_executor(
                    None, lambda: self.redis.delete(*keys)
                )
                logger.info(f"Cleared {deleted} cache entries matching pattern: {pattern}")
                return deleted
            
            return 0
            
        except Exception as e:
            logger.error(f"Cache pattern clear failed: {str(e)}")
            return 0
    
    async def get_stats(self) -> Dict[str, Any]:
        """
        Get cache statistics
        
        Returns:
            Cache statistics
        """
        try:
            info = await asyncio.get_event_loop().run_in_executor(None, self.redis.info)
            
            stats = {
                'connected_clients': info.get('connected_clients', 0),
                'used_memory_human': info.get('used_memory_human', '0'),
                'keyspace_hits': info.get('keyspace_hits', 0),
                'keyspace_misses': info.get('keyspace_misses', 0),
                'hit_rate': 0.0
            }
            
            total = stats['keyspace_hits'] + stats['keyspace_misses']
            if total > 0:
                stats['hit_rate'] = stats['keyspace_hits'] / total
            
            return stats
            
        except Exception as e:
            logger.warning(f"Cache stats failed: {str(e)}")
            return {}
    
    def _build_cache_key(self, key: str, data_type: str = None) -> str:
        """Build cache key with namespace"""
        if data_type:
            return f"cache:{data_type}:{key}"
        return f"cache:{key}"
    
    def _get_cache_config(self, data_type: str) -> CacheConfig:
        """Get cache configuration for data type"""
        if data_type and data_type in self.cache_configs:
            return self.cache_configs[data_type]
        
        # Default configuration
        return CacheConfig(tier=CacheTier.VOLATILE, ttl=3600, compression=True, serialize=True)
    
    async def _serialize_data(self, data: Any, config: CacheConfig) -> bytes:
        """Serialize and compress data based on configuration"""
        if not config.serialize:
            return str(data).encode('utf-8')
        
        # Serialize data
        if config.serialize:
            serialized = pickle.dumps(data)
        else:
            serialized = json.dumps(data).encode('utf-8')
        
        # Compress if enabled
        if config.compression:
            compressed = zlib.compress(serialized)
            return compressed
        
        return serialized
    
    async def _deserialize_data(self, raw_data: bytes, config: CacheConfig) -> Any:
        """Deserialize and decompress data based on configuration"""
        try:
            # Decompress if enabled
            if config.compression:
                try:
                    raw_data = zlib.decompress(raw_data)
                except zlib.error:
                    # Data might not be compressed
                    pass
            
            # Deserialize data
            if config.serialize:
                return pickle.loads(raw_data)
            else:
                return json.loads(raw_data.decode('utf-8'))
                
        except Exception as e:
            logger.warning(f"Data deserialization failed: {str(e)}")
            # Fallback: return raw data as string
            return raw_data.decode('utf-8', errors='ignore')

class RateLimiter:
    """
    Advanced rate limiting with sliding window algorithm
    """
    
    def __init__(self, redis_client: redis.Redis):
        self.redis = redis_client
    
    async def check_rate_limit(self, key: str, max_requests: int, window_seconds: int) -> Dict[str, Any]:
        """
        Check rate limit using sliding window algorithm
        
        Args:
            key: Rate limit key (e.g., user_id:action)
            max_requests: Maximum requests allowed in window
            window_seconds: Time window in seconds
            
        Returns:
            Rate limit status
        """
        try:
            current_time = time.time()
            window_start = current_time - window_seconds
            
            # Use Redis sorted set for sliding window
            pipeline = self.redis.pipeline()
            
            # Remove old requests
            pipeline.zremrangebyscore(key, 0, window_start)
            
            # Count current requests
            pipeline.zcard(key)
            
            # Add current request
            pipeline.zadd(key, {str(current_time): current_time})
            
            # Set expiration
            pipeline.expire(key, window_seconds)
            
            results = await asyncio.get_event_loop().run_in_executor(None, pipeline.execute)
            
            current_count = results[1]
            is_allowed = current_count <= max_requests
            
            remaining = max(0, max_requests - current_count)
            reset_time = int(current_time + window_seconds)
            
            status = {
                'allowed': is_allowed,
                'remaining': remaining,
                'reset_time': reset_time,
                'current_count': current_count,
                'max_requests': max_requests,
                'window_seconds': window_seconds
            }
            
            if not is_allowed:
                logger.warning(f"Rate limit exceeded for key: {key}")
            
            return status
            
        except Exception as e:
            logger.error(f"Rate limit check failed for key {key}: {str(e)}")
            # Fail open - allow request on error
            return {
                'allowed': True,
                'remaining': max_requests,
                'reset_time': int(time.time() + window_seconds),
                'current_count': 0,
                'max_requests': max_requests,
                'window_seconds': window_seconds,
                'error': True
            }
    
    async def get_rate_limit_status(self, key: str, max_requests: int, window_seconds: int) -> Dict[str, Any]:
        """
        Get current rate limit status without consuming a request
        
        Args:
            key: Rate limit key
            max_requests: Maximum requests allowed
            window_seconds: Time window in seconds
            
        Returns:
            Rate limit status
        """
        try:
            current_time = time.time()
            window_start = current_time - window_seconds
            
            pipeline = self.redis.pipeline()
            pipeline.zremrangebyscore(key, 0, window_start)
            pipeline.zcard(key)
            pipeline.ttl(key)
            
            results = await asyncio.get_event_loop().run_in_executor(None, pipeline.execute)
            
            current_count = results[1]
            ttl = results[2]
            
            remaining = max(0, max_requests - current_count)
            reset_time = int(current_time + (ttl if ttl > 0 else window_seconds))
            
            return {
                'allowed': current_count < max_requests,
                'remaining': remaining,
                'reset_time': reset_time,
                'current_count': current_count,
                'max_requests': max_requests,
                'window_seconds': window_seconds
            }
            
        except Exception as e:
            logger.error(f"Rate limit status check failed for key {key}: {str(e)}")
            return {
                'allowed': True,
                'remaining': max_requests,
                'reset_time': int(time.time() + window_seconds),
                'current_count': 0,
                'max_requests': max_requests,
                'window_seconds': window_seconds,
                'error': True
            }

class BatchProcessor:
    """
    Advanced batch processing with chunking and progress tracking
    """
    
    def __init__(self, redis_client: redis.Redis):
        self.redis = redis_client
        self.executor = ThreadPoolExecutor(max_workers=2)
    
    async def process_batch(
        self,
        items: List[Any],
        process_func: callable,
        batch_size: int = 50,
        max_concurrent: int = 3,
        progress_key: str = None
    ) -> Tuple[List[Any], List[Any]]:
        """
        Process items in batches with concurrency control
        
        Args:
            items: List of items to process
            process_func: Async function to process each item
            batch_size: Number of items per batch
            max_concurrent: Maximum concurrent batches
            progress_key: Redis key for progress tracking
            
        Returns:
            Tuple of (successful_results, failed_items)
        """
        try:
            total_items = len(items)
            if total_items == 0:
                return [], []
            
            # Initialize progress tracking
            if progress_key:
                await self._init_progress(progress_key, total_items)
            
            successful_results = []
            failed_items = []
            semaphore = asyncio.Semaphore(max_concurrent)
            
            # Process in batches
            for batch_start in range(0, total_items, batch_size):
                batch_end = min(batch_start + batch_size, total_items)
                batch_items = items[batch_start:batch_end]
                
                # Process batch with concurrency control
                batch_results = await self._process_batch_with_semaphore(
                    batch_items, process_func, semaphore, progress_key, batch_start
                )
                
                successful_results.extend(batch_results['successful'])
                failed_items.extend(batch_results['failed'])
                
                logger.info(
                    f"Batch {batch_start//batch_size + 1} completed: "
                    f"{len(batch_results['successful'])} successful, "
                    f"{len(batch_results['failed'])} failed"
                )
            
            # Cleanup progress tracking
            if progress_key:
                await self._cleanup_progress(progress_key)
            
            logger.info(
                f"Batch processing completed: {len(successful_results)} successful, "
                f"{len(failed_items)} failed out of {total_items} total"
            )
            
            return successful_results, failed_items
            
        except Exception as e:
            logger.error(f"Batch processing failed: {str(e)}")
            return [], items
    
    async def _process_batch_with_semaphore(
        self,
        batch_items: List[Any],
        process_func: callable,
        semaphore: asyncio.Semaphore,
        progress_key: str,
        batch_start: int
    ) -> Dict[str, List[Any]]:
        """Process a single batch with semaphore control"""
        async with semaphore:
            tasks = []
            for i, item in enumerate(batch_items):
                task = asyncio.create_task(
                    self._process_single_item(item, process_func, progress_key, batch_start + i)
                )
                tasks.append(task)
            
            results = await asyncio.gather(*tasks, return_exceptions=True)
            
            successful = []
            failed = []
            
            for i, result in enumerate(results):
                if isinstance(result, Exception):
                    logger.warning(f"Item processing failed: {str(result)}")
                    failed.append(batch_items[i])
                else:
                    successful.append(result)
            
            return {'successful': successful, 'failed': failed}
    
    async def _process_single_item(
        self,
        item: Any,
        process_func: callable,
        progress_key: str,
        item_index: int
    ) -> Any:
        """Process a single item with progress tracking"""
        try:
            result = await process_func(item)
            
            # Update progress
            if progress_key:
                await self._update_progress(progress_key, item_index + 1)
            
            return result
            
        except Exception as e:
            logger.error(f"Failed to process item {item_index}: {str(e)}")
            raise e
    
    async def _init_progress(self, progress_key: str, total_items: int) -> None:
        """Initialize progress tracking"""
        try:
            progress_data = {
                'total': total_items,
                'processed': 0,
                'start_time': time.time(),
                'last_update': time.time()
            }
            
            await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: self.redis.setex(progress_key, 3600, json.dumps(progress_data))
            )
        except Exception as e:
            logger.warning(f"Progress initialization failed: {str(e)}")
    
    async def _update_progress(self, progress_key: str, processed_count: int) -> None:
        """Update progress tracking"""
        try:
            progress_data = await asyncio.get_event_loop().run_in_executor(
                None, lambda: self.redis.get(progress_key)
            )
            
            if progress_data:
                progress = json.loads(progress_data)
                progress['processed'] = processed_count
                progress['last_update'] = time.time()
                
                # Calculate ETA
                elapsed = time.time() - progress['start_time']
                if processed_count > 0:
                    items_per_second = processed_count / elapsed
                    remaining = progress['total'] - processed_count
                    progress['eta_seconds'] = remaining / items_per_second if items_per_second > 0 else 0
                
                await asyncio.get_event_loop().run_in_executor(
                    None,
                    lambda: self.redis.setex(progress_key, 3600, json.dumps(progress))
                )
                
        except Exception as e:
            logger.warning(f"Progress update failed: {str(e)}")
    
    async def _cleanup_progress(self, progress_key: str) -> None:
        """Cleanup progress tracking"""
        try:
            await asyncio.get_event_loop().run_in_executor(
                None, lambda: self.redis.delete(progress_key)
            )
        except Exception as e:
            logger.warning(f"Progress cleanup failed: {str(e)}")
    
    async def get_progress(self, progress_key: str) -> Dict[str, Any]:
        """Get current progress status"""
        try:
            progress_data = await asyncio.get_event_loop().run_in_executor(
                None, lambda: self.redis.get(progress_key)
            )
            
            if progress_data:
                progress = json.loads(progress_data)
                
                # Calculate additional metrics
                elapsed = time.time() - progress['start_time']
                progress['elapsed_seconds'] = elapsed
                progress['percentage'] = (progress['processed'] / progress['total']) * 100
                
                if progress['processed'] > 0:
                    progress['items_per_second'] = progress['processed'] / elapsed
                
                return progress
            
            return {}
            
        except Exception as e:
            logger.warning(f"Progress retrieval failed: {str(e)}")
            return {}

class StorageHealth:
    """
    Storage health monitoring and maintenance
    """
    
    def __init__(self, redis_client: redis.Redis):
        self.redis = redis_client
    
    async def check_health(self) -> Dict[str, Any]:
        """
        Check storage health status
        
        Returns:
            Health status information
        """
        try:
            # Get Redis info
            info = await asyncio.get_event_loop().run_in_executor(None, self.redis.info)
            
            health = {
                'status': 'healthy',
                'redis_version': info.get('redis_version', 'unknown'),
                'used_memory': info.get('used_memory_human', '0'),
                'connected_clients': info.get('connected_clients', 0),
                'keyspace_hits': info.get('keyspace_hits', 0),
                'keyspace_misses': info.get('keyspace_misses', 0),
                'uptime_days': info.get('uptime_in_days', 0),
                'last_save_time': info.get('rdb_last_save_time', 0),
                'changes_since_last_save': info.get('rdb_changes_since_last_save', 0)
            }
            
            # Check memory usage
            used_memory = info.get('used_memory', 0)
            max_memory = info.get('maxmemory', 0)
            
            if max_memory > 0:
                memory_usage = used_memory / max_memory
                health['memory_usage_percent'] = round(memory_usage * 100, 2)
                
                if memory_usage > 0.9:
                    health['status'] = 'warning'
                    health['message'] = 'High memory usage'
            
            # Check connection count
            if health['connected_clients'] > 100:
                health['status'] = 'warning'
                health['message'] = 'High connection count'
            
            # Calculate hit rate
            total_commands = health['keyspace_hits'] + health['keyspace_misses']
            if total_commands > 0:
                health['hit_rate_percent'] = round((health['keyspace_hits'] / total_commands) * 100, 2)
            
            return health
            
        except Exception as e:
            logger.error(f"Health check failed: {str(e)}")
            return {
                'status': 'unhealthy',
                'error': str(e),
                'message': 'Failed to connect to Redis'
            }
    
    async def cleanup_expired(self) -> Dict[str, int]:
        """
        Cleanup expired keys and return statistics
        
        Returns:
            Cleanup statistics
        """
        try:
            # This is mostly handled by Redis automatically
            # We can add custom cleanup logic here if needed
            
            info = await asyncio.get_event_loop().run_in_executor(None, self.redis.info)
            
            return {
                'expired_keys': info.get('expired_keys', 0),
                'evicted_keys': info.get('evicted_keys', 0),
                'message': 'Redis handles expiration automatically'
            }
            
        except Exception as e:
            logger.error(f"Cleanup failed: {str(e)}")
            return {'error': str(e)}
    
    async def get_metrics(self) -> Dict[str, Any]:
        """
        Get storage metrics for monitoring
        
        Returns:
            Storage metrics
        """
        try:
            info = await asyncio.get_event_loop().run_in_executor(None, self.redis.info)
            
            metrics = {
                'timestamp': datetime.now().isoformat(),
                'memory': {
                    'used': info.get('used_memory', 0),
                    'peak': info.get('used_memory_peak', 0),
                    'fragmentation_ratio': info.get('mem_fragmentation_ratio', 0)
                },
                'clients': {
                    'connected': info.get('connected_clients', 0),
                    'blocked': info.get('blocked_clients', 0)
                },
                'stats': {
                    'commands_processed': info.get('total_commands_processed', 0),
                    'connections_received': info.get('total_connections_received', 0),
                    'keyspace_hits': info.get('keyspace_hits', 0),
                    'keyspace_misses': info.get('keyspace_misses', 0)
                },
                'persistence': {
                    'rdb_changes_since_save': info.get('rdb_changes_since_last_save', 0),
                    'rdb_last_save_time': info.get('rdb_last_save_time', 0)
                }
            }
            
            return metrics
            
        except Exception as e:
            logger.error(f"Metrics collection failed: {str(e)}")
            return {'error': str(e)}

# Initialize storage components
redis_client = redis.from_url(os.getenv('REDIS_URL', 'redis://localhost:6379'))
cache_manager = CacheManager(redis_client)
rate_limiter = RateLimiter(redis_client)
batch_processor = BatchProcessor(redis_client)
storage_health = StorageHealth(redis_client)

logger.info("Storage utilities initialized successfully")