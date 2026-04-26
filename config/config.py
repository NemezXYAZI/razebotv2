import os
from dotenv import load_dotenv
from pathlib import Path

load_dotenv()

class Config:
    """Bot configuration from environment variables"""
    
    BASE_DIR = Path(__file__).resolve().parent.parent
    
    # === Discord ===
    BOT_TOKEN = os.getenv("DISCORD_BOT_TOKEN", "")
    
    # === РОЛИ ===
    STAFF_ROLE_IDS = [int(id.strip()) for id in os.getenv("STAFF_ROLE_IDS", "").split(",") if id.strip()]
    ADMIN_ROLE_IDS = [int(id.strip()) for id in os.getenv("ADMIN_ROLE_IDS", "").split(",") if id.strip()]
    
    # === Роли кланов ===
    RAZE_ROLE_ID = int(os.getenv("RAZE_ROLE_ID", 0))
    PM_ROLE_ID = int(os.getenv("PM_ROLE_ID", 0))
    SHIZO_ROLE_ID = int(os.getenv("SHIZO_ROLE_ID", 0))
    NOVICE_ROLE_ID = int(os.getenv("NOVICE_ROLE_ID", 0)) 
    CERB_ROLE_ID = int(os.getenv("CERB_ROLE_ID", 0))
    WISP_ROLE_ID = int(os.getenv("WISP_ROLE_ID", 0))  # Новый клан

    # === Вычисляемые настройки ===
    CLAN_ROLE_IDS = {RAZE_ROLE_ID, PM_ROLE_ID, SHIZO_ROLE_ID, NOVICE_ROLE_ID, CERB_ROLE_ID, WISP_ROLE_ID}
    
    # === КАНАЛЫ и КАТЕГОРИИ ===
    TICKET_CHANNEL_ID = int(os.getenv("TICKET_CHANNEL_ID", 0))
    TICKET_CATEGORY_ID = int(os.getenv("TICKET_CATEGORY_ID", 0))
    TICKET_LOGS_CHANNEL_ID = int(os.getenv("TICKET_LOGS_CHANNEL_ID", 0))
    GEAR_CHANNEL_ID = int(os.getenv("GEAR_CHANNEL_ID", 0))
    
    # === Каналы посещаемости ===
    RAZE_ATTENDANCE_CHANNEL_ID = int(os.getenv("RAZE_ATTENDANCE_CHANNEL_ID", 0))
    PM_ATTENDANCE_CHANNEL_ID = int(os.getenv("PM_ATTENDANCE_CHANNEL_ID", 0))
    SHIZO_ATTENDANCE_CHANNEL_ID = int(os.getenv("SHIZO_ATTENDANCE_CHANNEL_ID", 0))
    CERB_ATTENDANCE_CHANNEL_ID = int(os.getenv("CERB_ATTENDANCE_CHANNEL_ID", 0))
    
    # === Каналы отсутствия ===
    ABSENCE_CHANNEL_ID = int(os.getenv("ABSENCE_CHANNEL_ID", 0))
    ABSENCE_REASONS_CHANNEL_ID = int(os.getenv("ABSENCE_REASONS_CHANNEL_ID", 0))
    RAZE_ABSENCE_REASONS_CHANNEL_ID = int(os.getenv("RAZE_ABSENCE_REASONS_CHANNEL_ID", 0))
    PM_ABSENCE_REASONS_CHANNEL_ID = int(os.getenv("PM_ABSENCE_REASONS_CHANNEL_ID", 0))
    SHIZO_ABSENCE_REASONS_CHANNEL_ID = int(os.getenv("SHIZO_ABSENCE_REASONS_CHANNEL_ID", 0))
    CERB_ABSENCE_REASONS_CHANNEL_ID = int(os.getenv("CERB_ABSENCE_REASONS_CHANNEL_ID", 0))

    SHOP_CHANNEL_ID = int(os.getenv("SHOP_CHANNEL_ID", 0))
    EVENT_CHANNEL_ID = int(os.getenv("EVENT_CHANNEL_ID", 0))
    SHOP_NOTIFICATIONS_CHANNEL_ID = int(os.getenv("SHOP_NOTIFICATIONS_CHANNEL_ID", 0))

    # === Database ===
    DB_HOST = os.getenv("DB_HOST", "localhost")
    DB_PORT = int(os.getenv("DB_PORT", 3306))
    DB_USER = os.getenv("DB_USER", "")
    DB_PASSWORD = os.getenv("DB_PASSWORD", "")
    DB_NAME = os.getenv("DB_NAME", "")
    DB_POOL_MINSIZE = int(os.getenv("DB_POOL_MINSIZE", 2))
    DB_POOL_MAXSIZE = int(os.getenv("DB_POOL_MAXSIZE", 10))
    
    # === Google Sheets ===
    GOOGLE_SERVICE_ACCOUNT_PATH = os.getenv("GOOGLE_SERVICE_ACCOUNT_PATH", "")
    if GOOGLE_SERVICE_ACCOUNT_PATH:
        GOOGLE_SERVICE_ACCOUNT_PATH = str((BASE_DIR / GOOGLE_SERVICE_ACCOUNT_PATH).resolve())
    
    ROSTER_SHEET_ID = os.getenv("ROSTER_SHEET_ID", "")
    PM_ROSTER_SHEET_ID = os.getenv("PM_ROSTER_SHEET_ID", "")
    EVENT_SHEET_ID = os.getenv("EVENT_SHEET_ID", "")
    
    # === ClanWar settings ===
    CW_TIME = os.getenv("CW_TIME", "20:00 МСК")
    
    @staticmethod
    def validate():
        """Валидация конфигурации при запуске бота"""
        errors = []
        
        if not Config.BOT_TOKEN:
            errors.append("❌ DISCORD_BOT_TOKEN не указан в .env")
        
        if not Config.DB_PASSWORD:
            errors.append("❌ DB_PASSWORD не указан в .env")
        
        if not Config.GOOGLE_SERVICE_ACCOUNT_PATH:
            errors.append("❌ GOOGLE_SERVICE_ACCOUNT_PATH не указан в .env")
        elif not os.path.exists(Config.GOOGLE_SERVICE_ACCOUNT_PATH):
            errors.append(f"❌ Файл service account не найден: {Config.GOOGLE_SERVICE_ACCOUNT_PATH}")
        
        if not Config.ADMIN_ROLE_IDS:
            errors.append("⚠️ ADMIN_ROLE_IDS пуст. Команды модерации не будут работать!")
        
        critical = {
            "TICKET_CHANNEL_ID": Config.TICKET_CHANNEL_ID,
            "TICKET_CATEGORY_ID": Config.TICKET_CATEGORY_ID,
            "ABSENCE_CHANNEL_ID": Config.ABSENCE_CHANNEL_ID,
            "ABSENCE_REASONS_CHANNEL_ID": Config.ABSENCE_REASONS_CHANNEL_ID,
            "SHOP_CHANNEL_ID": Config.SHOP_CHANNEL_ID,
            "EVENT_CHANNEL_ID": Config.EVENT_CHANNEL_ID,
            "SHOP_NOTIFICATIONS_CHANNEL_ID": Config.SHOP_NOTIFICATIONS_CHANNEL_ID,
        }
        
        for name, value in critical.items():
            if not value:
                errors.append(f"⚠️ {name} = 0 — проверьте .env")
        
        important_roles = {
            "RAZE_ROLE_ID": Config.RAZE_ROLE_ID,
            "PM_ROLE_ID": Config.PM_ROLE_ID,
            "SHIZO_ROLE_ID": Config.SHIZO_ROLE_ID,
            "NOVICE_ROLE_ID": Config.NOVICE_ROLE_ID,
            "CERB_ROLE_ID": Config.CERB_ROLE_ID,
            "WISP_ROLE_ID": Config.WISP_ROLE_ID,
        }
        for name, value in important_roles.items():
            if not value:
                errors.append(f"⚠️ {name} = 0 — автовыдача/блокировка роли не будет работать")
        
        if errors:
            print("\n".join(errors))
            raise ValueError("Конфигурация содержит ошибки. См. выше.")
        
        print("✅ Конфигурация валидна!")
    
    @staticmethod
    def get_service_account_info() -> dict:
        """Безопасно получить информацию о service account"""
        try:
            import json
            with open(Config.GOOGLE_SERVICE_ACCOUNT_PATH, 'r') as f:
                data = json.load(f)
                return {
                    "client_email": data.get("client_email", "unknown"),
                    "project_id": data.get("project_id", "unknown")
                }
        except:
            return {"client_email": "error", "project_id": "error"}