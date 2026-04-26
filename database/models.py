import aiomysql
import logging

logger = logging.getLogger(__name__)

CREATE_TABLES_SQL = """
-- ==========================================
-- ТАБЛИЦЫ БЕЗ ВНЕШНИХ КЛЮЧЕЙ
-- ==========================================

-- Таблица заявок в клан (старая система)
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
    clan_info TEXT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci,
    point_of_interesting TEXT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci,
    status ENUM('Pending','RAZE','PM','SHIZO','CERB','Denied','Closed') DEFAULT 'Pending',
    denial_reason TEXT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci,
    ticket_type VARCHAR(50) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci DEFAULT 'clan',
    closed_by_discord_id BIGINT,
    closed_by_username VARCHAR(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci,
    closed_at TIMESTAMP NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_discord_id (discord_id),
    INDEX idx_status (status),
    INDEX idx_nickname (in_game_nickname(191)),
    INDEX idx_created_at (created_at),
    INDEX idx_closed_by (closed_by_discord_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Таблица заявок v2 - БЕЗ FOREIGN KEY
CREATE TABLE IF NOT EXISTS applications_v2 (
    id INT PRIMARY KEY AUTO_INCREMENT,
    discord_id BIGINT NOT NULL,
    discord_username VARCHAR(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL,
    ticket_type ENUM('clan_app', 'alliance_offer', 'ally_role') NOT NULL,
    real_name VARCHAR(100) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci,
    in_game_nickname VARCHAR(100) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci,
    age INT,
    kd_ratio VARCHAR(50) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci,
    referral_source TEXT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci,
    cw_attendance VARCHAR(200) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci,
    clan_name VARCHAR(100) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci,
    details TEXT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci,
    screenshots_provided BOOLEAN DEFAULT FALSE,
    status VARCHAR(50) DEFAULT 'Pending',
    resolved_by BIGINT,
    closed_by BIGINT,
    close_reason TEXT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci,
    denial_reason TEXT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci,
    ally_role_given VARCHAR(100) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci,
    notes TEXT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_discord_id (discord_id),
    INDEX idx_ticket_type (ticket_type),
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

-- Таблица сообщений посещаемости 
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

-- Таблица скриншотов из тикетов (без FOREIGN KEY для совместимости)
CREATE TABLE IF NOT EXISTS ticket_screenshots (
    id INT PRIMARY KEY AUTO_INCREMENT,
    ticket_id INT NOT NULL,
    discord_id BIGINT NOT NULL,
    discord_username VARCHAR(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci,
    image_url TEXT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci,
    uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_ticket_id (ticket_id),
    INDEX idx_discord_id (discord_id),
    INDEX idx_uploaded_at (uploaded_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ==========================================
-- ТАБЛИЦЫ С ВНЕШНИМИ КЛЮЧАМИ 
-- ==========================================

-- Таблица связи каналов с заявками (v2) - БЕЗ FOREIGN KEY чтобы избежать проблем
CREATE TABLE IF NOT EXISTS ticket_channels (
    id INT PRIMARY KEY AUTO_INCREMENT,
    channel_id BIGINT UNIQUE NOT NULL,
    app_id INT NOT NULL,
    ticket_type VARCHAR(50) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_channel_id (channel_id),
    INDEX idx_app_id (app_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
"""

async def init_database(pool: aiomysql.Pool):
    """Initialize database tables"""
    try:
        async with pool.acquire() as conn:
            async with conn.cursor() as cur:
                # Split SQL by semicolon and execute each statement
                statements = [s.strip() for s in CREATE_TABLES_SQL.split(';') if s.strip()]
                
                for statement in statements:
                    try:
                        await cur.execute(statement)
                    except aiomysql.Error as e:
                        # Игнорируем ошибки "already exists"
                        if 'already exists' in str(e).lower():
                            logger.info(f"Table already exists, skipping")
                            continue
                        # Игнорируем ошибки внешних ключей
                        if 'foreign key' in str(e).lower() or 'errno 150' in str(e).lower():
                            logger.warning(f"Foreign key warning: {e}")
                            continue
                        logger.error(f"❌ Error executing SQL: {e}")
                        logger.error(f"Statement: {statement[:200]}...")
                        raise
                
                await conn.commit()
                logger.info("✅ All database tables initialized successfully")
                
                # Verify tables exist
                await cur.execute("SHOW TABLES")
                tables = await cur.fetchall()
                table_names = [t[0] for t in tables]
                logger.info(f"📋 Available tables: {', '.join(table_names)}")
                
    except Exception as e:
        logger.error(f"❌ Failed to initialize database: {e}")
        raise

