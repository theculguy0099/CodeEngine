"""
RabbitMQ Queue Management
==========================
Connection and channel management for RabbitMQ.
"""

import pika
import json
from typing import Callable, Optional
from contextlib import contextmanager

from ..common.config import settings
from ..common.logger import api_logger, worker_logger


class QueueConnection:
    """Manages RabbitMQ connection and channels"""
    
    def __init__(self):
        self.connection: Optional[pika.BlockingConnection] = None
        self.channel: Optional[pika.channel.Channel] = None
    
    def connect(self) -> None:
        """Establish connection to RabbitMQ"""
        try:
            credentials = pika.PlainCredentials(
                settings.RABBITMQ_USER,
                settings.RABBITMQ_PASSWORD
            )
            
            parameters = pika.ConnectionParameters(
                host=settings.RABBITMQ_HOST,
                port=settings.RABBITMQ_PORT,
                virtual_host=settings.RABBITMQ_VHOST,
                credentials=credentials,
                heartbeat=600,
                blocked_connection_timeout=300
            )
            
            self.connection = pika.BlockingConnection(parameters)
            self.channel = self.connection.channel()
            
            # Declare queue with durability
            self.channel.queue_declare(
                queue=settings.RABBITMQ_QUEUE_NAME,
                durable=True,
                arguments={
                    'x-max-length': 10000,  # Max queue size
                    'x-message-ttl': 3600000,  # Message TTL: 1 hour
                }
            )
            
            api_logger.info(f"Connected to RabbitMQ at {settings.RABBITMQ_HOST}:{settings.RABBITMQ_PORT}")
            
        except Exception as e:
            api_logger.error(f"Failed to connect to RabbitMQ: {e}")
            raise
    
    def disconnect(self) -> None:
        """Close connection"""
        try:
            if self.channel and self.channel.is_open:
                self.channel.close()
            if self.connection and self.connection.is_open:
                self.connection.close()
            api_logger.info("Disconnected from RabbitMQ")
        except Exception as e:
            api_logger.error(f"Error disconnecting from RabbitMQ: {e}")
    
    def publish(self, message: dict, priority: int = 5) -> None:
        """
        Publish message to queue.
        
        Args:
            message: Message dictionary (will be JSON serialized)
            priority: Message priority (0-9, higher = more priority)
        """
        try:
            if not self.channel or not self.channel.is_open:
                self.connect()
            
            self.channel.basic_publish(
                exchange='',
                routing_key=settings.RABBITMQ_QUEUE_NAME,
                body=json.dumps(message),
                properties=pika.BasicProperties(
                    delivery_mode=2,  # Persistent
                    priority=priority,
                    content_type='application/json'
                )
            )
            
            api_logger.debug(f"Published message: {message.get('job_id', 'unknown')}")
            
        except Exception as e:
            api_logger.error(f"Failed to publish message: {e}")
            # Try to reconnect
            self.connect()
            raise
    
    def consume(
        self,
        callback: Callable,
        prefetch_count: int = 1
    ) -> None:
        """
        Start consuming messages.
        
        Args:
            callback: Function to call for each message
            prefetch_count: Number of messages to prefetch
        """
        try:
            if not self.channel or not self.channel.is_open:
                self.connect()
            
            # Set QoS
            self.channel.basic_qos(prefetch_count=prefetch_count)
            
            # Start consuming
            self.channel.basic_consume(
                queue=settings.RABBITMQ_QUEUE_NAME,
                on_message_callback=callback,
                auto_ack=False
            )
            
            worker_logger.info(f"Started consuming from queue '{settings.RABBITMQ_QUEUE_NAME}'")
            self.channel.start_consuming()
            
        except KeyboardInterrupt:
            worker_logger.info("Stopping consumer...")
            self.channel.stop_consuming()
        except Exception as e:
            worker_logger.error(f"Consumer error: {e}")
            raise


@contextmanager
def queue_connection():
    """Context manager for queue connection"""
    conn = QueueConnection()
    try:
        conn.connect()
        yield conn
    finally:
        conn.disconnect()
