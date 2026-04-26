import aiomysql
import asyncio
from config.config import Config
import ssl
import logging
from typing import Any, List, Dict, Optional
from functools import wraps

logger = logging.getLogger(__name__)

def retry_on_error(max_retries: int = 3, delay: float = 1.0):
    """Декоратор для автоматического ретрая при ошибках базы"""
    def decorator(func):
        @wraps(func)
        async def wrapper(self, *args, **kwargs):
            for attempt in range(max_retries):
                try:
                    return await func(self, *args, **kwargs)
                except aiomysql.OperationalError as e:
                    if attempt == max_retries - 1:
                        logger.error(f"❌ DB OperationalError after {max_retries} attempts: {e}")
                        raise
                    logger.warning(f"⚠️ DB error (attempt {attempt+1}/{max_retries}): {e}")
                    await asyncio.sleep(delay)
                except aiomysql.Error as e:
                    logger.error(f"❌ DB error: {e}")
                    raise
        return wrapper
    return decorator

CREATE_TABLES_SQL = """
-- Таблица заявок в клан
CREATE TABLE IF NOT EXISTS applications (
    id INT PRIMARY KEY AUTO_INCREMENT,
    discord_id BIGINT NOT NULL,
    discord_username VARCHAR(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL,
    in_game_nickname VARCHAR(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL,
    real_name VARCHAR(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci,
    age INT,
    kd_ratio VARCHAR(100) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci,
    timezone VARCHAR(50) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci,
    activity_days VARCHAR(50) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci,
    referral_source TEXT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci,
    effective_hp_gear TEXT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci,
    session_tabs TEXT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci,
    combined_details TEXT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci,
    status ENUM('Pending','RAZE','PM','SHIZO','CERB','Denied','Closed') DEFAULT 'Pending',
    denial_reason TEXT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_discord_id (discord_id),
    INDEX idx_status (status),
    INDEX idx_nickname (in_game_nickname(191)),
    INDEX idx_created_at (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Таблица ответов на посещаемость КВ
CREATE TABLE IF NOT EXISTS attendance_responses (
    id INT PRIMARY KEY AUTO_INCREMENT,
    discord_id BIGINT NOT NULL,
    discord_username VARCHAR(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL,
    clan VARCHAR(50) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL,
    cw_date DATE NOT NULL,
    status VARCHAR(50) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL,
    reason TEXT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY unique_response (discord_id, clan, cw_date),
    INDEX idx_date_clan (cw_date, clan),
    INDEX idx_discord_id (discord_id),
    INDEX idx_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Таблица сообщений посещаемости (для reattach_views)
CREATE TABLE IF NOT EXISTS attendance_messages (
    id INT PRIMARY KEY AUTO_INCREMENT,
    message_id BIGINT NOT NULL,
    channel_id BIGINT NOT NULL,
    clan VARCHAR(50) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL,
    cw_date DATE NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY unique_message (message_id),
    INDEX idx_channel_date (channel_id, cw_date),
    INDEX idx_clan_date (clan, cw_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Таблица отсутствий/AFK
CREATE TABLE IF NOT EXISTS absences (
    id INT PRIMARY KEY AUTO_INCREMENT,
    discord_id BIGINT NOT NULL,
    discord_username VARCHAR(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL,
    message_id BIGINT NOT NULL,
    message_content TEXT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci,
    channel_id BIGINT,
    is_afk BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_discord_id (discord_id),
    INDEX idx_created_at (created_at),
    INDEX idx_message_id (message_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Таблица очков активности (магазин)
CREATE TABLE IF NOT EXISTS activity_points (
    id INT PRIMARY KEY AUTO_INCREMENT,
    discord_id BIGINT NOT NULL,
    points INT DEFAULT 0 CHECK (points >= 0),
    last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY unique_user (discord_id),
    INDEX idx_points (points)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Таблица скриншотов из тикетов
CREATE TABLE IF NOT EXISTS ticket_screenshots (
    id INT PRIMARY KEY AUTO_INCREMENT,
    ticket_id INT NOT NULL,
    discord_id BIGINT NOT NULL,
    discord_username VARCHAR(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci,
    image_url TEXT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci,
    uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (ticket_id) REFERENCES applications(id) ON DELETE CASCADE,
    INDEX idx_ticket_id (ticket_id),
    INDEX idx_discord_id (discord_id),
    INDEX idx_uploaded_at (uploaded_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Таблица товаров магазина
CREATE TABLE IF NOT EXISTS shop_items (
    id INT PRIMARY KEY AUTO_INCREMENT,
    name VARCHAR(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL,
    description TEXT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci,
    cost INT NOT NULL CHECK (cost > 0),
    stock INT DEFAULT -1 CHECK (stock >= -1),
    role_reward_id BIGINT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_cost (cost),
    INDEX idx_stock (stock)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Таблица событий
CREATE TABLE IF NOT EXISTS events (
    id INT PRIMARY KEY AUTO_INCREMENT,
    name VARCHAR(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL,
    description TEXT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci,
    max_participants INT NOT NULL,
    event_date VARCHAR(100) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci,
    created_by_discord_id BIGINT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    status ENUM('active', 'completed', 'cancelled') DEFAULT 'active',
    completed_by_discord_id BIGINT,
    message_id BIGINT,
    channel_id BIGINT,
    INDEX idx_status (status),
    INDEX idx_created_by (created_by_discord_id),
    INDEX idx_created_at (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Таблица участников событий
CREATE TABLE IF NOT EXISTS event_participants (
    id INT PRIMARY KEY AUTO_INCREMENT,
    event_id INT NOT NULL,
    discord_id BIGINT NOT NULL,
    discord_username VARCHAR(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL,
    participated BOOLEAN DEFAULT TRUE,
    points_received INT DEFAULT 0,
    joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (event_id) REFERENCES events(id) ON DELETE CASCADE,
    UNIQUE KEY unique_participant (event_id, discord_id),
    INDEX idx_event_id (event_id),
    INDEX idx_discord_id (discord_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Таблица покупок
CREATE TABLE IF NOT EXISTS purchases (
    id INT PRIMARY KEY AUTO_INCREMENT,
    discord_id BIGINT NOT NULL,
    item_id INT NOT NULL,
    purchased_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (item_id) REFERENCES shop_items(id) ON DELETE RESTRICT,
    INDEX idx_discord_id (discord_id),
    INDEX idx_item_id (item_id),
    INDEX idx_purchased_at (purchased_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Таблица голосовых часов (для статистики)
CREATE TABLE IF NOT EXISTS voice_hours (
    id INT PRIMARY KEY AUTO_INCREMENT,
    discord_id BIGINT NOT NULL,
    channel_id BIGINT NOT NULL,
    hours FLOAT DEFAULT 0,
    recorded_date DATE NOT NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY unique_voice_session (discord_id, channel_id, recorded_date),
    INDEX idx_discord_date (discord_id, recorded_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Таблица логов действий
CREATE TABLE IF NOT EXISTS action_logs (
    id INT PRIMARY KEY AUTO_INCREMENT,
    discord_id BIGINT NOT NULL,
    discord_username VARCHAR(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci,
    action_type VARCHAR(50) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL,
    target_id BIGINT,
    details TEXT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_discord_id (discord_id),
    INDEX idx_action_type (action_type),
    INDEX idx_created_at (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
"""


class Database:
    def __init__(self):
        self.pool: Optional[aiomysql.Pool] = None
        self._is_closing = False
    
    async def connect(self):
        """Create connection pool with SSL (required for PebbleHost) and initialize tables"""
        logger.info("Connecting to database...")
        
        ssl_ctx = ssl.create_default_context()
        ssl_ctx.check_hostname = False
        ssl_ctx.verify_mode = ssl.CERT_NONE
        
        try:
            self.pool = await aiomysql.create_pool(
                host=Config.DB_HOST,
                user=Config.DB_USER,
                password=Config.DB_PASSWORD,
                db=Config.DB_NAME,
                port=Config.DB_PORT,
                minsize=Config.DB_POOL_MINSIZE,
                maxsize=Config.DB_POOL_MAXSIZE,
                autocommit=True,
                charset='utf8mb4',
                cursorclass=aiomysql.cursors.DictCursor,
                ssl=ssl_ctx,
                pool_recycle=3600,
                connect_timeout=10,
            )
            
            await self._test_connection()
            logger.info("✅ Database connected successfully")
            
            # Initialize tables after successful connection
            await self._init_tables()
            
        except Exception as e:
            logger.error(f"❌ Database connection failed: {e}", exc_info=True)
            raise
    
    async def _test_connection(self):
        """Test if database connection is working"""
        async with self.pool.acquire() as conn:
            async with conn.cursor() as cursor:
                await cursor.execute("SELECT 1 as test")
                result = await cursor.fetchone()
                if not result or result['test'] != 1:
                    raise Exception("Database test query failed")
    
    async def _init_tables(self):
        """Initialize all database tables if they don't exist"""
        try:
            logger.info("🔄 Initializing database tables...")
            
            async with self.pool.acquire() as conn:
                async with conn.cursor() as cursor:
                    # Split SQL by semicolon and execute each statement
                    statements = [s.strip() for s in CREATE_TABLES_SQL.split(';') if s.strip()]
                    
                    for statement in statements:
                        try:
                            await cursor.execute(statement)
                        except aiomysql.Error as e:
                            logger.error(f"❌ Error executing SQL: {e}")
                            logger.error(f"Statement: {statement[:200]}...")
                            raise
                    
                    await conn.commit()
                    
            logger.info("✅ All database tables initialized successfully")
            
            # Verify tables exist
            tables = await self.fetchall("SHOW TABLES")
            table_names = [list(t.values())[0] for t in tables]
            logger.info(f"📋 Available tables: {', '.join(table_names)}")
            
        except Exception as e:
            logger.error(f"❌ Failed to initialize database tables: {e}")
            raise
    
    @retry_on_error(max_retries=3, delay=1.0)
    async def execute(self, query: str, params: tuple = None) -> int:
        """Execute a query with automatic retries"""
        async with self.pool.acquire() as conn:
            async with conn.cursor() as cursor:
                start_time = asyncio.get_event_loop().time()
                await cursor.execute(query, params)
                execution_time = asyncio.get_event_loop().time() - start_time
                
                if execution_time > 1.0:
                    logger.warning(f"Slow query ({execution_time:.2f}s): {query[:100]}...")
                
                return cursor.lastrowid
    
    @retry_on_error(max_retries=3, delay=1.0)
    async def fetchall(self, query: str, params: tuple = None) -> List[Dict]:
        """Fetch all rows with automatic retries"""
        async with self.pool.acquire() as conn:
            async with conn.cursor() as cursor:
                start_time = asyncio.get_event_loop().time()
                await cursor.execute(query, params)
                results = await cursor.fetchall()
                execution_time = asyncio.get_event_loop().time() - start_time
                
                if execution_time > 1.0:
                    logger.warning(f"Slow fetchall ({execution_time:.2f}s): {query[:100]}...")
                
                return results
    
    @retry_on_error(max_retries=3, delay=1.0)
    async def fetchone(self, query: str, params: tuple = None) -> Optional[Dict]:
        """Fetch one row with automatic retries"""
        async with self.pool.acquire() as conn:
            async with conn.cursor() as cursor:
                start_time = asyncio.get_event_loop().time()
                await cursor.execute(query, params)
                result = await cursor.fetchone()
                execution_time = asyncio.get_event_loop().time() - start_time
                
                if execution_time > 1.0:
                    logger.warning(f"Slow fetchone ({execution_time:.2f}s): {query[:100]}...")
                
                return result
    
    @retry_on_error(max_retries=3, delay=1.0)
    async def executemany(self, query: str, params_list: List[tuple]) -> None:
        """Execute many queries with automatic retries"""
        async with self.pool.acquire() as conn:
            async with conn.cursor() as cursor:
                start_time = asyncio.get_event_loop().time()
                await cursor.executemany(query, params_list)
                execution_time = asyncio.get_event_loop().time() - start_time
                
                if execution_time > 1.0:
                    logger.warning(f"Slow executemany ({execution_time:.2f}s): {query[:100]}...")
    
    async def ping(self) -> bool:
        """Keep-alive: проверка соединения"""
        try:
            await self.fetchone("SELECT 1")
            return True
        except Exception as e:
            logger.error(f"❌ Database ping failed: {e}")
            return False
    
    async def close(self):
        """Close pool gracefully"""
        if self.pool and not self._is_closing:
            self._is_closing = True
            logger.info("Closing database pool...")
            self.pool.close()
            await self.pool.wait_closed()
            logger.info("✅ Database pool closed")