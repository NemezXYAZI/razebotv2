import gspread
from google.oauth2.service_account import Credentials
from config.config import Config
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional
import gspread.utils
import os
import logging
from decimal import Decimal

logger = logging.getLogger(__name__)


class SheetsClient:
    def __init__(self):
        scopes = [
            "https://www.googleapis.com/auth/spreadsheets",
            "https://www.googleapis.com/auth/drive.file",
            "https://www.googleapis.com/auth/drive"
        ]

        if not os.path.exists(Config.GOOGLE_SERVICE_ACCOUNT_PATH):
            raise FileNotFoundError(
                f"❌ Service account file not found: {Config.GOOGLE_SERVICE_ACCOUNT_PATH}\n"
                f"Проверьте GOOGLE_SERVICE_ACCOUNT_PATH в .env"
            )

        try:
            self.creds = Credentials.from_service_account_file(
                Config.GOOGLE_SERVICE_ACCOUNT_PATH,
                scopes=scopes
            )
            self.client = gspread.authorize(self.creds)
            self.roster_id = Config.ROSTER_SHEET_ID
            self._test_connection()

        except Exception as e:
            logger.error(f"Failed to initialize SheetsClient: {e}")
            raise

    # ----------  CONNECTION TEST  ----------
    def _test_connection(self):
        try:
            if self.roster_id:
                test_sheet = self.client.open_by_key(self.roster_id)
                logger.info(f"✅ Google Sheets API connected. Test sheet: {test_sheet.title}")
            else:
                test_sheet = self.client.openall()[0]
                logger.info(f"✅ Google Sheets API connected. First available sheet: {test_sheet.title}")
        except Exception as e:
            logger.warning(f"⚠️ Google API test failed: {e}. Some operations may not work.")

    # ----------  CLAN ROSTER  ----------
    def update_clan_roster(self, clan_name: str, data: List[Dict[str, Any]]) -> bool:
        try:
            if not self.roster_id:
                logger.warning(f"ROSTER_SHEET_ID пуст, пропуск обновления {clan_name}")
                return False

            sheet = self.client.open_by_key(self.roster_id)

            try:
                worksheet = sheet.worksheet(clan_name)
                worksheet.clear()
            except gspread.exceptions.WorksheetNotFound:
                worksheet = sheet.add_worksheet(
                    title=clan_name,
                    rows=str(len(data) + 10),
                    cols="15"
                )

            if not data:
                logger.info(f"✅ {clan_name} sheet cleared (no data)")
                return True

            headers = list(data[0].keys()) if isinstance(data[0], dict) else ["No Data"]
            sheet_data = [headers]

            for row in data:
                sheet_data.append([str(row.get(col, '')) for col in headers])

            worksheet.update(
                f'A1:{gspread.utils.rowcol_to_a1(len(sheet_data), len(headers))}',
                sheet_data
            )

            worksheet.format('A1:Z1', {
                'textFormat': {'bold': True, 'foregroundColor': {'red': 1, 'green': 1, 'blue': 1}},
                'backgroundColor': {'red': 0.2, 'green': 0.2, 'blue': 0.2},
                'horizontalAlignment': 'CENTER'
            })

            worksheet.columns_auto_resize(0, len(headers))
            logger.info(f"✅ Successfully updated {clan_name} roster")
            return True

        except gspread.exceptions.APIError as e:
            if "403" in str(e):
                logger.error(f"❌ Access denied (403) for {clan_name}. Check Google Drive sharing settings.")
            elif "429" in str(e):
                logger.error(f"❌ Rate limit exceeded for {clan_name}. Slow down requests.")
            else:
                logger.error(f"❌ Google API error in {clan_name}: {e}")
            return False
        except Exception as e:
            logger.error(f"❌ Sheets error in {clan_name}: {e}", exc_info=True)
            return False

    # ----------  SHOP SHEET  ----------
    def update_shop_sheet(self, data: List[Dict[str, Any]]) -> bool:
        """Обновляет лист магазина в EVENT_SHEET_ID"""
        if not Config.EVENT_SHEET_ID:
            logger.warning("EVENT_SHEET_ID not set, skipping shop sheet")
            return False
        return self.update_sheet_data("Магазин", data, sheet_id=Config.EVENT_SHEET_ID)

    # ----------  EVENTS SHEET  ----------
    def update_events_sheet(self, data: List[Dict[str, Any]]) -> bool:
        """Обновляет отдельную таблицу ивентов"""
        if not Config.EVENT_SHEET_ID:
            logger.warning("EVENT_SHEET_ID not set, skipping events sheet update")
            return False

        # преобразуем Decimal
        for row in data:
            for key, val in row.items():
                row[key] = self._clean_for_sheets(val)

        return self.update_sheet_data("Ивенты", data, sheet_id=Config.EVENT_SHEET_ID)

    # ----------  UTILS  ----------
    def _clean_for_sheets(self, value: Any) -> Any:
        """Преобразует Decimal в int/float для Google Sheets"""
        if isinstance(value, Decimal):
            return int(value) if value % 1 == 0 else float(value)
        return value

    def update_sheet_data(self, sheet_name: str, data: List[List[Any]], *, sheet_id: Optional[str] = None) -> bool:
        """Универсальный метод обновления листа"""
        try:
            target_id = sheet_id or self.roster_id
            if not target_id:
                logger.warning(f"Sheet ID пуст, пропуск обновления {sheet_name}")
                return False

            sheet = self.client.open_by_key(target_id)

            try:
                worksheet = sheet.worksheet(sheet_name)
                worksheet.clear()
            except gspread.exceptions.WorksheetNotFound:
                rows = max(len(data), 10)
                cols = max(len(data[0]) if data else 1, 10)
                worksheet = sheet.add_worksheet(title=sheet_name, rows=str(rows), cols=str(cols))

            if not data or not data[0]:
                logger.info(f"✅ {sheet_name} sheet cleared (no data)")
                return True

            # очищаем данные от Decimal
            cleaned_data = []
            for row in data:
                cleaned_row = [self._clean_for_sheets(cell) for cell in row]
                cleaned_data.append(cleaned_row)

            worksheet.update('A1', cleaned_data)

            if len(cleaned_data) > 0:
                worksheet.format('A1:Z1', {
                    'textFormat': {'bold': True, 'foregroundColor': {'red': 1, 'green': 1, 'blue': 1}},
                    'backgroundColor': {'red': 0.2, 'green': 0.2, 'blue': 0.2},
                    'horizontalAlignment': 'CENTER'
                })
                worksheet.columns_auto_resize(0, len(cleaned_data[0]))

            logger.info(f"✅ Successfully updated {sheet_name} sheet")
            return True

        except Exception as e:
            logger.error(f"❌ Sheets update error for {sheet_name}: {e}", exc_info=True)
            return False