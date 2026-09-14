"""QML-safe language and calendar presentation for VG VISTA.

Inspection records keep their durable Gregorian ISO timestamps.  This module
only produces display strings and small primitive-only maps for QML; it never
writes, normalises, or replaces an inspection timestamp in storage.

The Solar Hijri conversion is a self-contained implementation of the
Borkowski/Jalaali algorithm.  It intentionally has a bounded production
contract (1800-01-01 through 2256-12-31), rather than silently applying an
unverified arithmetic calendar outside the range where it matches modern
Iranian/Intl calendar behaviour.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import re
from types import MappingProxyType
from typing import Any
try:
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
except ImportError:  # pragma: no cover - Python 3.9+ always provides zoneinfo.
    ZoneInfo = None  # type: ignore[assignment,misc]
    ZoneInfoNotFoundError = Exception  # type: ignore[assignment,misc]

from PySide6.QtCore import QObject, Property, Signal, Slot


LANGUAGE_ENGLISH = "en"
LANGUAGE_FARSI = "fa"
SUPPORTED_LANGUAGES = (LANGUAGE_ENGLISH, LANGUAGE_FARSI)

# ``datetime.weekday()`` values: Monday=0 through Sunday=6.
SATURDAY_WEEK_START = 5
FRIDAY_WEEK_END = 4

# The Borkowski/Jalaali model is explicitly bounded here.  A report older or
# newer than this should surface a clear Gregorian fallback instead of a
# plausible-looking but unverified Solar Hijri date.
MIN_JALALI_SOURCE_DATE = date(1800, 1, 1)
MAX_JALALI_SOURCE_DATE = date(2256, 12, 31)

_PERSIAN_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
_ASCII_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")
_JALALI_MONTHS_FA = (
    "فروردین",
    "اردیبهشت",
    "خرداد",
    "تیر",
    "مرداد",
    "شهریور",
    "مهر",
    "آبان",
    "آذر",
    "دی",
    "بهمن",
    "اسفند",
)
_JALALI_MONTHS_EN = (
    "Farvardin",
    "Ordibehesht",
    "Khordad",
    "Tir",
    "Mordad",
    "Shahrivar",
    "Mehr",
    "Aban",
    "Azar",
    "Dey",
    "Bahman",
    "Esfand",
)
_GREGORIAN_MONTHS_EN = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
_WEEKDAYS_EN = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)
_WEEKDAYS_FA = (
    "دوشنبه",
    "سه‌شنبه",
    "چهارشنبه",
    "پنجشنبه",
    "جمعه",
    "شنبه",
    "یکشنبه",
)

# These are reviewed operator-facing phrases carried forward from the mature
# Widgets HMI.  The catalogue is deliberately finite: an unlisted string is
# returned in its original English form, never machine-translated or guessed.
PERSIAN_TRANSLATIONS: Mapping[str, str] = MappingProxyType(
    {
        "MBPAC QC Station": "ایستگاه کنترل کیفیت MBPAC",
        "Product/Recipe:": "محصول/دستورالعمل:",
        "AUTO MODE": "حالت خودکار",
        "CALIBRATION": "کالیبراسیون",
        "REPORTS": "گزارش‌ها",
        "MANUAL TEST": "آزمون دستی",
        "OPTIONS": "تنظیمات",
        "Auto Mode": "حالت خودکار",
        "Calibration": "کالیبراسیون",
        "Reports": "گزارش‌ها",
        "Manual Test": "آزمون دستی",
        "Options": "تنظیمات",
        "QUALITY CONTROL · PRODUCTION HISTORY": "کنترل کیفیت · سوابق تولید",
        "Inspection Reports": "گزارش‌های بازرسی",
        "RECIPE FILTER": "فیلتر دستورالعمل",
        "All recipes": "همه دستورالعمل‌ها",
        "REFRESH": "به‌روزرسانی",
        "Daily": "روزانه",
        "Weekly": "هفتگی",
        "Monthly": "ماهانه",
        "Yearly": "سالانه",
        "Custom range": "بازه دلخواه",
        "Custom start:": "شروع دلخواه:",
        "End:": "پایان:",
        "Today": "امروز",
        "This week": "این هفته",
        "This month": "این ماه",
        "This year": "امسال",
        "Custom": "دلخواه",
        "Week": "هفته",
        "TOTAL GLASSES": "کل شیشه‌ها",
        "PASS": "قبول",
        "FAIL": "رد",
        "PASS RATE": "نرخ قبولی",
        "PASS / FAIL SPLIT": "تفکیک قبول / رد",
        "FAILURE CAUSES": "علت‌های رد",
        "FAILURE DETAIL · SIGNED DIRECTION": "جزئیات رد · جهت‌دار",
        "INSPECTION EVENT LOG": "رویدادهای بازرسی",
        "PROCESSED AT": "زمان پردازش",
        "RECIPE": "دستورالعمل",
        "RECIPE TO CALIBRATE": "دستورالعمل برای کالیبراسیون",
        "REMOVE RECIPE": "حذف دستورالعمل",
        "Remove this recipe from the active station?": "این دستورالعمل از ایستگاه فعال حذف شود؟",
        "The selected recipe will be removed from the active list and moved to this workstation's recoverable archive. It cannot be the recipe currently loaded for Auto Mode.": "دستورالعمل انتخاب‌شده از فهرست فعال خارج و به آرشیو قابل‌بازیابی این ایستگاه منتقل می‌شود. این دستورالعمل نمی‌تواند همان دستورالعمل بارگذاری‌شده برای حالت خودکار باشد.",
        "RESULT": "نتیجه",
        "FAILURE DETAIL": "جزئیات رد",
        "FAILURE CATEGORY": "دسته رد",
        "POSITIVE (+)": "مثبت (+)",
        "NEGATIVE (−)": "منفی (−)",
        "ZERO / OTHER": "صفر / سایر",
        "TOTAL": "کل",
        "PROCESSING TIMELINE · STACKED RESULTS": "روند پردازش · نتایج انباشته",
        "GLASSES PROCESSED": "شیشه‌های پردازش‌شده",
        "TIME · HOURS": "زمان · ساعت‌ها",
        "TIME · DAYS": "زمان · روزها",
        "TIME · WEEKS": "زمان · هفته‌ها",
        "TIME · MONTHS": "زمان · ماه‌ها",
        "BASEPLATE NOT FOUND": "عدم تشخیص پایه آینه",
        "BASEPLATE ABSENCE": "عدم حضور پایه آینه",
        "OTHER FAIL": "سایر خطاها",
        "Options are saved automatically for this workstation.": "تنظیمات برای این ایستگاه کاری خودکار ذخیره می‌شوند.",
        "Language & Regional Settings": "زبان و تنظیمات منطقه‌ای",
        "Application language": "زبان برنامه",
        "English": "English",
        "Farsi (فارسی)": "فارسی",
        "Use Solar Hijri (Jalali) calendar": "استفاده از تقویم هجری شمسی (جلالی)",
        "Weeks run Saturday through Friday": "هفته‌ها از شنبه تا جمعه محاسبه می‌شوند",
        "START": "شروع",
        "Start date": "تاریخ شروع",
        "End date": "تاریخ پایان",
        "SELECT DATE": "انتخاب تاریخ",
        "PREVIOUS MONTH": "ماه قبل",
        "NEXT MONTH": "ماه بعد",
        "STOP": "توقف",
        "STATION CYCLE": "چرخه ایستگاه",
        "New glass unlocks in": "شیشه جدید پس از این زمان مجاز می‌شود:",
        "seconds": "ثانیه",
        "INSPECTION STATUS": "وضعیت بازرسی",
        "CURRENT RESULT": "نتیجه جاری",
        "CONFIDENCE": "اطمینان",
        "ACCEPTANCE LIMITS": "حدود پذیرش",
        "CALIBRATION STATUS": "وضعیت کالیبراسیون",
        "Calibration workspace": "محیط کالیبراسیون",
        "Live inspection diagnostics, golden reference setup, and recipe management": "تشخیص زنده بازرسی، تنظیم مرجع طلایی و مدیریت دستورالعمل‌ها",
        "LIVE DIAGNOSTICS": "تشخیص زنده",
        "INSPECTION RESULT": "نتیجه بازرسی",
        "CALIBRATE RECIPE": "کالیبراسیون دستورالعمل",
        "ADD RECIPE": "افزودن دستورالعمل",
        "NORMAL CALIBRATION": "کالیبراسیون عادی",
        "Select a recipe, verify live detection, capture its golden reference, then set the acceptance limits.": "دستورالعمل را انتخاب کنید، تشخیص زنده را بررسی کنید، مرجع طلایی را ثبت کنید و سپس حدود پذیرش را تنظیم کنید.",
        "GOLDEN REFERENCE": "مرجع طلایی",
        "CAPTURE GOLDEN": "ثبت مرجع طلایی",
        "FINALIZE": "نهایی‌سازی",
        "ADD A NEW RECIPE": "افزودن دستورالعمل جدید",
        "Create a clean workspace for a new product. It stays unavailable in Auto Mode until a golden reference is captured and finalized.": "برای محصول جدید یک محیط کاری تمیز بسازید. تا ثبت و نهایی‌سازی مرجع طلایی، در حالت خودکار قابل استفاده نخواهد بود.",
        "Recipe name": "نام دستورالعمل",
        "CREATE RECIPE WORKSPACE": "ایجاد محیط دستورالعمل",
        "RECIPE MANAGEMENT": "مدیریت دستورالعمل",
        "REMOVE SELECTED RECIPE": "حذف دستورالعمل انتخاب‌شده",
        "PROCESS": "تشخیص کامل",
        "LIMIT": "حد",
        "Waiting for detection": "در انتظار تشخیص",
        "APPLY LIMITS": "اعمال حدود",
        "Confirm calibration limits": "تأیید حدود کالیبراسیون",
        "This archives the selected non-active recipe. Its production history remains available.": "دستورالعمل غیرفعال انتخاب‌شده بایگانی می‌شود و سابقه تولید آن باقی می‌ماند.",
        "Baseplate detected": "پایه آینه تشخیص داده شد",
        "Baseplate not detected · searching": "پایه آینه تشخیص داده نشد · در حال جست‌وجو",
        "Auto Mode paused automatically. Live inspection diagnostics are active without saving reports or sending PLC results.": "حالت خودکار به‌طور خودکار متوقف شد. تشخیص زنده بدون ذخیره گزارش یا ارسال نتیجه به PLC فعال است.",
        "Golden reference captured. Existing tolerances were preserved; review and finalize this recipe.": "مرجع طلایی ثبت شد. تلرانس‌های موجود حفظ شدند؛ آن‌ها را بررسی و دستورالعمل را نهایی کنید.",
        "LIVE CAMERA READING": "خوانش دوربین زنده",
        "SAVED GOLDEN REFERENCE": "مرجع طلایی ذخیره‌شده",
        "Config:": "پیکربندی:",
        "View:": "نما:",
        "GRAB FRAME": "دریافت فریم",
        "RUN ONCE": "اجرای یک‌باره",
        "Product Management": "مدیریت محصول",
        "Current product:": "محصول فعلی:",
        "CREATE PRODUCT": "ایجاد محصول",
        "DUPLICATE SELECTED PRODUCT": "تکثیر محصول انتخاب‌شده",
        "CAPTURE GOLDEN + SET EXPECTED": "ثبت مرجع طلایی + تنظیم مقدار مرجع",
        "Preview": "پیش‌نمایش",
        "START LIVE PREVIEW": "شروع پیش‌نمایش زنده",
        "STOP PREVIEW": "توقف پیش‌نمایش",
        "SAVE PRODUCT JSON": "ذخیره JSON محصول",
        "SAVE LIMITS": "ذخیره تلرانس‌ها",
        "RAW": "خام",
        "PROC": "پردازش‌شده",
        "OVERLAY": "پوشش",
        "READY": "آماده",
        "READY FOR NEXT GLASS": "آماده برای شیشه بعدی",
        "RESULT SAVED": "نتیجه ذخیره شد",
        "WAITING FOR PLC ACK": "در انتظار تأیید PLC",
        "IDLE": "بیکار",
        "RUNNING": "در حال اجرا",
        "FAULT": "خطا",
        "ANGLE": "زاویه",
        "TRACK": "در حال بررسی",
        "SEARCH": "جست‌وجو",
        "SEARCHING": "در حال جست‌وجو",
        "SETUP": "تنظیم اولیه",
        "SETUP REQUIRED": "نیازمند تنظیم",
        "ALIGNED": "هم‌راستا",
        "VERIFYING": "در حال تأیید",
        "OFFSET": "دارای انحراف",
        "LIVE": "زنده",
        "Status:": "وضعیت:",
        "Alarm:": "هشدار:",
        "Current size:": "اندازه فعلی:",
        "Scale:": "مقیاس:",
        "Expected:": "مقدار مرجع:",
        "Saved:": "ذخیره‌شده:",
        "Live:": "زنده:",
        "Tolerances:": "تلرانس‌ها:",
        "Within recipe limits": "در محدوده دستورالعمل",
        "Outside acceptance limits": "خارج از حدود پذیرش",
        "Ready for inspection": "آماده بازرسی",
        "No product loaded": "محصولی بارگذاری نشده است",
        "No recorded failures in this period": "در این بازه خطایی ثبت نشده است",
        "No inspections recorded in this period": "در این بازه بازرسی ثبت نشده است",
        "PROCESSED": "پردازش‌شده",
        "A result is saved only after the selected state holds for this confirmation period.": "نتیجه فقط پس از پایدار ماندن وضعیت انتخاب‌شده در این بازه تأیید ذخیره می‌شود.",
        "A successful change is backed up before the recipe configuration is atomically replaced.": "هر تغییر موفق پیش از جایگزینی اتمی پیکربندی دستورالعمل پشتیبان‌گیری می‌شود.",
        "ACCEPTANCE LIMIT": "حد پذیرش",
        "Accessibility & interface": "دسترسی‌پذیری و رابط کاربری",
        "ACTIVE RECIPE": "دستورالعمل فعال",
        "After a result is saved, the station must stay clear for this long before a new report can be recorded.": "پس از ذخیره نتیجه، ایستگاه باید برای این مدت خالی بماند تا گزارش جدید ثبت شود.",
        "APPLICATION LANGUAGE": "زبان برنامه",
        "APPLY RANGE": "اعمال بازه",
        "Apply recipe acceptance limits?": "حدود پذیرش دستورالعمل اعمال شود؟",
        "APPLY TO RECIPE": "اعمال برای دستورالعمل",
        "Approved recipe facts, physical tolerances, and baseplate reference health": "مشخصات تأییدشده دستورالعمل، تلرانس‌های فیزیکی و سلامت مرجع پایه آینه",
        "Auto Inspection": "بازرسی خودکار",
        "Auto Mode pauses automatically when Calibration opens. Saving validates the values, recalculates the px cache, and creates a backup plus audit record.": "با باز شدن کالیبراسیون، حالت خودکار به‌طور خودکار متوقف می‌شود. ذخیره‌سازی مقدارها را اعتبارسنجی کرده، کش پیکسلی را دوباره محاسبه می‌کند و پشتیبان و رکورد ممیزی می‌سازد.",
        "Auto Mode paused automatically. The live camera remains available for calibration.": "حالت خودکار به‌طور خودکار متوقف شد. دوربین زنده برای کالیبراسیون در دسترس می‌ماند.",
        "Auto Mode must be stopped. Saving recalculates the recipe's px cache from its calibrated scale and creates a backup plus workstation audit record.": "حالت خودکار باید متوقف باشد. ذخیره‌سازی کش پیکسلی دستورالعمل را از مقیاس کالیبره‌شده محاسبه کرده و پشتیبان و رکورد ممیزی ایستگاه ایجاد می‌کند.",
        "Auto Mode must be stopped. Saving validates the values, recalculates the px cache from the calibrated scale, and creates a backup plus audit record.": "حالت خودکار باید متوقف باشد. ذخیره‌سازی مقدارها را اعتبارسنجی کرده، کش پیکسلی را از مقیاس کالیبره‌شده محاسبه می‌کند و پشتیبان و رکورد ممیزی ایجاد می‌کند.",
        "AUTO MODE OWNS CAMERA": "دوربین در اختیار حالت خودکار است",
        "Based on": "بر پایه",
        "BASEPLATE EVIDENCE": "شواهد پایه آینه",
        "Baseplate orientation acceptance": "پذیرش جهت پایه آینه",
        "Calibration workspace": "محیط کالیبراسیون",
        "CAMERA AVAILABLE": "دوربین در دسترس است",
        "Camera connection required": "اتصال دوربین لازم است",
        "CAMERA FAULT": "خطای دوربین",
        "CAMERA STANDBY": "دوربین آماده‌به‌کار",
        "CAMERA WARM · LIVE PREVIEW READY": "آماده‌سازی دوربین کامل است · پیش‌نمایش زنده آماده است",
        "CANCEL": "انصراف",
        "CAPTURE & RUN DIAGNOSTIC": "ثبت فریم و اجرای عیب‌یابی",
        "CAPTURE GOLDEN": "ثبت مرجع طلایی",
        "Capture a frame to review the recipe measurements and pass/fail details.": "برای بررسی اندازه‌گیری‌های دستورالعمل و جزئیات قبول/رد یک فریم ثبت کنید.",
        "Capture and inspect one frame without changing the production cycle or creating a report": "یک فریم را بدون تغییر چرخه تولید یا ایجاد گزارش ثبت و بررسی کنید",
        "CAPTURE IN PROGRESS": "ثبت فریم در حال انجام است",
        "CAPTURE MODE": "حالت ثبت",
        "CAPTURING": "در حال ثبت",
        "Capturing and measuring frame": "در حال ثبت و اندازه‌گیری فریم",
        "CAPTURING DIAGNOSTIC FRAME": "در حال ثبت فریم عیب‌یابی",
        "CAPTURING DIAGNOSTIC FRAME…": "در حال ثبت فریم عیب‌یابی…",
        "CATEGORY": "دسته",
        "CAUSE": "علت",
        "Changes core touch targets and text across the app. Current layout remains safe at 80–140%.": "اندازه اهداف لمسی و متن را در سراسر برنامه تغییر می‌دهد. چیدمان فعلی در محدوده ۸۰ تا ۱۴۰٪ ایمن می‌ماند.",
        "Choose a view and capture one frame. The frame will be measured with the loaded recipe but will not create a production record.": "یک نما را انتخاب و یک فریم ثبت کنید. فریم با دستورالعمل بارگذاری‌شده اندازه‌گیری می‌شود، اما رکورد تولید ایجاد نخواهد کرد.",
        "CLEAR-STATION DELAY": "تأخیر خالی‌بودن ایستگاه",
        "CLEARING STATION": "در حال خالی‌شدن ایستگاه",
        "RE-ARMING IN": "آماده‌سازی مجدد تا",
        "REMOVE CURRENT GLASS TO BEGIN RE-ARM": "برای آماده‌سازی مجدد، شیشه فعلی را بردارید",
        "CONFIRM & SAVE": "تأیید و ذخیره",
        "FINALIZE RECIPE": "نهایی‌سازی دستورالعمل",
        "Confirmed inspections in this range": "بازرسی‌های تأییدشده در این بازه",
        "Confirmed result distribution": "توزیع نتایج تأییدشده",
        "CONNECTING": "در حال اتصال",
        "CONNECTING CAMERA": "در حال اتصال دوربین",
        "CONTROL SIZE": "اندازه کنترل‌ها",
        "Create a clean staging folder for a new product. It cannot run in Auto Mode until a golden reference is captured and approved.": "برای محصول جدید یک پوشه آماده‌سازی تمیز ایجاد کنید. تا زمانی که مرجع طلایی ثبت و تأیید نشود، در حالت خودکار قابل اجرا نیست.",
        "CREATE WORKSPACE": "ایجاد محیط کاری",
        "CURRENT DECISION": "تصمیم فعلی",
        "CUSTOM": "دلخواه",
        "Decision confidence": "اطمینان تصمیم",
        "Designed for troubleshooting, setup verification, and calibration review—not conveyor release decisions.": "برای عیب‌یابی، تأیید تنظیمات و بازبینی کالیبراسیون طراحی شده است؛ نه تصمیم‌های آزادسازی نوار نقاله.",
        "Diagnostic camera unavailable": "دوربین عیب‌یابی در دسترس نیست",
        "Diagnostic control": "کنترل عیب‌یابی",
        "Diagnostic measurements": "اندازه‌گیری‌های عیب‌یابی",
        "DIAGNOSTIC ONLY · NO REPORT": "فقط عیب‌یابی · بدون گزارش",
        "DIAGNOSTIC VIEW": "نمای عیب‌یابی",
        "DISPLAY OUTPUT": "نمایش خروجی",
        "END": "پایان",
        "ENGLISH": "انگلیسی",
        "Enter X / Y in mm and angle in degrees. Validate first, then explicitly save the approved limits to this recipe.": "X و Y را بر حسب میلی‌متر و زاویه را بر حسب درجه وارد کنید. ابتدا اعتبارسنجی کنید، سپس حدود تأییدشده را صریحاً برای این دستورالعمل ذخیره کنید.",
        "Enter X / Y in mm and angle in degrees, then save. VG VISTA validates and converts them to the recipe pixel values automatically.": "X و Y را بر حسب میلی‌متر و زاویه را بر حسب درجه وارد کرده و ذخیره کنید. VG VISTA آن‌ها را اعتبارسنجی و خودکار به مقادیر پیکسلی دستورالعمل تبدیل می‌کند.",
        "Every confirmed failure cause in the selected range.": "تمام علت‌های رد تأییدشده در بازه انتخاب‌شده.",
        "Excel and PDF export will use this same durable record; they will not recalculate production results.": "خروجی اکسل و PDF از همین رکورد پایدار استفاده می‌کنند و نتایج تولید را دوباره محاسبه نخواهند کرد.",
        "Failure causes": "علت‌های رد",
        "Failure detail · signed direction": "جزئیات رد · جهت علامت‌دار",
        "Farsi applies a right-to-left layout, reviewed operator labels, Persian digits, and Solar Hijri date presentation immediately.": "فارسی بلافاصله چیدمان راست‌به‌چپ، برچسب‌های بازبینی‌شده اپراتور، ارقام فارسی و نمایش تاریخ هجری شمسی را اعمال می‌کند.",
        "Glass handoff protection": "حفاظت تحویل شیشه",
        "Golden reference & geometry": "مرجع طلایی و هندسه",
        "Includes baseplate-not-found events": "شامل رویدادهای عدم تشخیص پایه آینه",
        "INSPECTION ACTIVE": "بازرسی فعال است",
        "INSPECTING": "در حال بازرسی",
        "INSPECTION CONTROL": "کنترل بازرسی",
        "INSPECTION CYCLE": "چرخه بازرسی",
        "Inspection history": "سوابق بازرسی",
        "Inspection is on standby": "بازرسی در حالت آماده‌به‌کار است",
        "Inspection reports": "گزارش‌های بازرسی",
        "Inspection service active · result recording and PLC telemetry are isolated from the UI.": "سرویس بازرسی فعال است · ثبت نتایج و تله‌متری PLC از رابط کاربری ایزوله هستند.",
        "Inspection service stopped · select a recipe and start when the station is ready.": "سرویس بازرسی متوقف است · دستورالعمل را انتخاب کرده و هنگام آماده‌بودن ایستگاه شروع کنید.",
        "Keeps a confirmed baseplate alarm visible while removing the pulse animation.": "هشدار تأییدشده پایه آینه را قابل مشاهده نگه می‌دارد و انیمیشن ضربانی را حذف می‌کند.",
        "Language & regional presentation": "زبان و نمایش منطقه‌ای",
        "Live calibration reference": "مرجع زنده کالیبراسیون",
        "LIVE CAMERA": "دوربین زنده",
        "LIVE DECISION FIELD": "میدان تصمیم زنده",
        "LIVE INSPECTION STATUS": "وضعیت زنده بازرسی",
        "LIVE PREVIEW": "پیش‌نمایش زنده",
        "Manual diagnostic test": "آزمون عیب‌یابی دستی",
        "Manual Test temporarily owns the camera for one frame. Stop Auto Mode first; the result remains a technician diagnostic and is never entered into Reports.": "آزمون دستی برای یک فریم مالک موقت دوربین می‌شود. ابتدا حالت خودکار را متوقف کنید؛ نتیجه فقط عیب‌یابی تکنسین است و وارد گزارش‌ها نمی‌شود.",
        "MEASUREMENT": "اندازه‌گیری",
        "Measurement overlay": "پوشش اندازه‌گیری",
        "Measurement values from the captured frame. They are not production records.": "مقادیر اندازه‌گیری از فریم ثبت‌شده هستند و رکورد تولید نیستند.",
        "MONTH": "ماه",
        "MOVE DOWN": "انتقال به پایین",
        "MOVE UP": "انتقال به بالا",
        "Navigation order": "ترتیب ناوبری",
        "New recipe workspace": "محیط کاری دستورالعمل جدید",
        "NO BASEPLATE": "بدون پایه آینه",
        "BASEPLATE DETECTED": "پایه آینه تشخیص داده شد",
        "CANDIDATE": "در حال تأیید",
        "CHECKING BASEPLATE": "در حال بررسی پایه آینه",
        "CONFIRMED": "تأیید شد",
        "DECISION CONFIDENCE": "اطمینان تصمیم",
        "FITTED NOTCH CONFIRMED · BASEPLATE ABSENT": "ناچ شیشه تأیید شد · پایه آینه تشخیص داده نشد",
        "HOLDING CURRENT GLASS": "شیشه فعلی نگه داشته شده است",
        "INSPECTING CURRENT GLASS": "در حال بازرسی شیشه فعلی",
        "SEARCHING FOR FITTED NOTCH": "در حال جست‌وجوی ناچ شیشه",
        "TRACKING": "در حال ردیابی",
        "VERIFYING BASEPLATE POSITION": "در حال بررسی موقعیت پایه آینه",
        "WAITING FOR FITTED NOTCH": "در انتظار ناچ شیشه",
        "WAITING FOR RECIPE SETUP": "در انتظار تنظیم دستورالعمل",
        "No completed inspections": "بازرسی تکمیل‌شده‌ای وجود ندارد",
        "No confirmed failures in this range.": "در این بازه رد تأییدشده‌ای وجود ندارد.",
        "No diagnostic measurements yet": "هنوز اندازه‌گیری عیب‌یابی وجود ندارد",
        "NO MEASUREMENT": "بدون اندازه‌گیری",
        "No recipe loaded": "دستورالعملی بارگذاری نشده است",
        "No valid recipe loaded": "دستورالعمل معتبر بارگذاری نشده است",
        "One frame is captured, measured, and displayed here. Reports and Auto Mode cycle state are left untouched.": "یک فریم در اینجا ثبت، اندازه‌گیری و نمایش داده می‌شود. گزارش‌ها و وضعیت چرخه حالت خودکار تغییری نمی‌کنند.",
        "Options & commissioning": "تنظیمات و راه‌اندازی",
        "Pass / fail split": "تفکیک قبول / رد",
        "Play confirmed baseplate alarm sound": "پخش صدای هشدار تأییدشده پایه آینه",
        "Positive and negative counts show which side of the approved position caused each saved failure.": "شمارش مثبت و منفی نشان می‌دهد کدام سمت موقعیت تأییدشده باعث هر رد ذخیره‌شده شده است.",
        "Prevents brief tracking dropouts from being counted as a new glass.": "از شمارش قطع‌های کوتاه ردیابی به‌عنوان شیشه جدید جلوگیری می‌کند.",
        "Processed diagnostic frame": "فریم عیب‌یابی پردازش‌شده",
        "Processing timeline": "روند زمانی پردازش",
        "Read-only calibration facts currently used by inspection": "اطلاعات کالیبراسیون فقط‌خواندنی که اکنون در بازرسی استفاده می‌شوند",
        "Read-only visual context for the selected recipe. The camera warms when VG VISTA starts, and this view never starts, stops, or takes ownership of Auto Mode's camera.": "زمینه تصویری فقط‌خواندنی برای دستورالعمل انتخاب‌شده. دوربین با شروع VG VISTA آماده‌سازی می‌شود و این نما هرگز دوربین حالت خودکار را شروع، متوقف یا در اختیار نمی‌گیرد.",
        "Ready for a diagnostic capture": "آماده ثبت عیب‌یابی",
        "Recipe acceptance limits": "حدود پذیرش دستورالعمل",
        "Recipe name — e.g. C920PRO_207_BSTEST": "نام دستورالعمل — مثال: C920PRO_207_BSTEST",
        "RECIPE REQUIRED": "دستورالعمل لازم است",
        "Recipe tolerance conversion": "تبدیل تلرانس دستورالعمل",
        "Reduce visual alarm flashing": "کاهش چشمک هشدار دیداری",
        "Report window": "بازه گزارش",
        "Reports use Saturday through Friday weeks and accept Solar Hijri dates for custom ranges.": "گزارش‌ها هفته را از شنبه تا جمعه محاسبه کرده و تاریخ هجری شمسی را برای بازه‌های دلخواه می‌پذیرند.",
        "RESTORE DEFAULTS": "بازگردانی پیش‌فرض‌ها",
        "RESULT CONFIRMATION": "تأیید نتیجه",
        "results": "نتیجه",
        "Saved Auto Mode results only. Custom range dates are inclusive.": "فقط نتایج ذخیره‌شده حالت خودکار. تاریخ‌های بازه دلخواه شامل ابتدا و انتها هستند.",
        "Saved results": "نتایج ذخیره‌شده",
        "saved results in this range": "نتیجه ذخیره‌شده در این بازه",
        "Select a workspace tab, then move it. The left navigation rail updates immediately.": "یک برگه محیط کاری را انتخاب و سپس جابه‌جا کنید. نوار ناوبری چپ فوراً به‌روزرسانی می‌شود.",
        "Sizing is applied through the shared VG VISTA design tokens.": "اندازه‌بندی با توکن‌های طراحی مشترک VG VISTA اعمال می‌شود.",
        "Stacked results by hour, day, week, or month. Every column includes its exact processed count and a scaled Y-axis.": "نتایج انباشته بر حسب ساعت، روز، هفته یا ماه. هر ستون شمارش دقیق پردازش‌شده و محور Y مقیاس‌دار دارد.",
        "Start and Stop stay available while this page is scrolled.": "شروع و توقف هنگام پیمایش این صفحه در دسترس می‌مانند.",
        "START INSPECTION": "شروع بازرسی",
        "Stop Auto Mode and wait for its camera session to close before starting a one-shot diagnostic test.": "حالت خودکار را متوقف کنید و پیش از آزمون عیب‌یابی تک‌فریم منتظر آزادشدن جلسه دوربین بمانید.",
        "SYSTEM STATUS": "وضعیت سامانه",
        "Technician workflow boundary": "مرز گردش‌کار تکنسین",
        "The decision field must gather confidence for this long before a PASS or FAIL can be recorded.": "میدان تصمیم باید پیش از ثبت قبول یا رد، برای این مدت اطمینان جمع کند.",
        "The opening direction matters; the rule must be validated before it can be used to reject a production glass.": "جهت دهانه مهم است؛ این قاعده باید پیش از استفاده برای رد شیشه تولید اعتبارسنجی شود.",
        "The selected display does not change Auto Mode settings or the loaded recipe.": "نمای انتخاب‌شده تنظیمات حالت خودکار یا دستورالعمل بارگذاری‌شده را تغییر نمی‌دهد.",
        "The workstation remembers the operator-facing layout and reporting-week preference.": "ایستگاه کاری چیدمان اپراتور و ترجیح هفته گزارش را به خاطر می‌سپارد.",
        "This action becomes available when Auto Mode is stopped, its camera is released, and a valid recipe is loaded.": "این عمل زمانی در دسترس می‌شود که حالت خودکار متوقف، دوربین آن آزاد و دستورالعمل معتبر بارگذاری شده باشد.",
        "This changes only the selected recipe's X, Y, and angle tolerances. X and Y are stored in mm and recalculated to px using the saved calibrated scale. A pre-change backup and audit record are created automatically.": "این کار فقط تلرانس‌های X، Y و زاویه دستورالعمل انتخاب‌شده را تغییر می‌دهد. X و Y بر حسب میلی‌متر ذخیره و با مقیاس کالیبره‌شده به پیکسل محاسبه می‌شوند. پیش از تغییر، پشتیبان و رکورد ممیزی خودکار ایجاد می‌شود.",
        "TIMESTAMP": "زمان ثبت",
        "TODAY": "امروز",
        "Tolerance change audit": "ممیزی تغییر تلرانس",
        "TOTAL PROCESSED": "کل پردازش‌شده",
        "Unmodified camera frame": "فریم بدون تغییر دوربین",
        "Use ISO dates; both selected dates are included.": "از تاریخ‌های ISO استفاده کنید؛ هر دو تاریخ انتخاب‌شده شامل بازه هستند.",
        "Use Solar Hijri (Jalali) calendar": "استفاده از تقویم هجری شمسی (جلالی)",
        "Use Solar Hijri YYYY/MM/DD dates; both selected dates are included.": "از تاریخ‌های هجری شمسی YYYY/MM/DD استفاده کنید؛ هر دو تاریخ انتخاب‌شده شامل بازه هستند.",
        "VALIDATE LIMITS": "اعتبارسنجی حدود",
        "VALUE": "مقدار",
        "Visual evidence remains available when sound is muted. Sound is rate-limited and only starts after fitted notch presence is confirmed.": "شواهد دیداری با قطع صدا نیز در دسترس می‌مانند. صدا محدود به نرخ است و فقط پس از تأیید حضور شیار منطبق آغاز می‌شود.",
        "Waiting for the diagnostic frame…": "در انتظار فریم عیب‌یابی…",
        "Warming camera": "در حال آماده‌سازی دوربین",
        "WEEK": "هفته",
        "Within approved recipe limits": "در حدود تأییدشده دستورالعمل",
        "WORKSPACE": "محیط کاری",
        "Workstation preferences apply immediately and are stored outside the installed application files.": "تنظیمات ایستگاه کاری بلافاصله اعمال و خارج از فایل‌های نصب برنامه ذخیره می‌شوند.",
        "X OFFSET": "انحراف X",
        "Y OFFSET": "انحراف Y",
        "YEAR": "سال",
        "Notch presence was confirmed before the absent-baseplate failure was recorded.": "پیش از ثبت خطای نبود پایه آینه، حضور شیار تأیید شد.",
        "Horizontal offset outside the approved recipe limit.": "انحراف افقی خارج از حد تأییدشده دستورالعمل است.",
        "Vertical offset outside the approved recipe limit.": "انحراف عمودی خارج از حد تأییدشده دستورالعمل است.",
        "Baseplate orientation outside the approved recipe limit.": "جهت پایه آینه خارج از حد تأییدشده دستورالعمل است.",
        "Confirmed by the inspection engine.": "توسط موتور بازرسی تأیید شد.",
        "Loading report range…": "در حال بارگذاری بازه گزارش…",
        "The next failure will appear with its recorded cause, colour, and signed-direction detail.": "رد بعدی با علت ثبت‌شده، رنگ و جزئیات جهت علامت‌دار نمایش داده می‌شود.",
        "Updated from the local durable inspection record.": "گزارش از سوابق پایدار محلی بازرسی به‌روزرسانی شد.",
        "Hover over a column to see every result count.": "برای دیدن تعداد هر نتیجه، نشانگر را روی ستون نگه دارید.",
        "PROCESSED": "پردازش‌شده",
        "No completed inspection records in this range": "رکورد بازرسی تکمیل‌شده‌ای در این بازه وجود ندارد",
        "Direction detail appears after the first confirmed X, Y, or angle failure.": "جزئیات جهت پس از نخستین رد تأییدشده X، Y یا زاویه نمایش داده می‌شود.",
        "Within limits": "در محدوده",
        "No saved inspection results match this range and recipe.": "هیچ نتیجه بازرسی ذخیره‌شده‌ای با این بازه و دستورالعمل مطابقت ندارد.",
        "Showing the newest 250 records. Older records remain in the local inspection database.": "۲۵۰ رکورد جدیدتر نمایش داده می‌شود. رکوردهای قدیمی‌تر در پایگاه داده محلی بازرسی باقی می‌مانند.",
        "INSPECTION READY": "آماده بازرسی",
        "REVIEW REQUIRED": "نیازمند بازبینی",
        "NO RECIPE": "بدون دستورالعمل",
        "Enter a safe product name to create a setup workspace.": "برای ایجاد محیط راه‌اندازی، نام محصول معتبر وارد کنید.",
        "AWAITING GOLDEN CAPTURE": "در انتظار ثبت مرجع طلایی",
        "LIVE SHARED CAMERA": "دوربین مشترک زنده",
        "Live calibration feed · inspection paused · golden capture and tolerance setup are available": "نمای زنده کالیبراسیون · بازرسی متوقف است · ثبت مرجع طلایی و تنظیم تلرانس در دسترس است",
        "CAMERA CONNECTING": "در حال اتصال دوربین",
        "SHARED CAMERA STANDBY": "دوربین مشترک آماده‌به‌کار",
        "Camera is connecting": "دوربین در حال اتصال است",
        "Shared camera is on standby": "دوربین مشترک آماده‌به‌کار است",
        "The camera is being opened in the background. This reference panel will update when live frames arrive.": "دوربین در پس‌زمینه باز می‌شود. این پنل مرجع با رسیدن فریم‌های زنده به‌روزرسانی خواهد شد.",
        "VG VISTA warms the shared camera at startup. Calibration never claims the USB device or interrupts production.": "VG VISTA دوربین مشترک را هنگام راه‌اندازی آماده می‌کند. کالیبراسیون هرگز دستگاه USB را در اختیار نمی‌گیرد یا تولید را متوقف نمی‌کند.",
        "Live scene reference · Auto Mode owns the camera · no calibration action is being recorded": "مرجع صحنه زنده · دوربین در اختیار حالت خودکار است · هیچ عمل کالیبراسیونی ثبت نمی‌شود",
        "Read-only shared view · last rendered image is retained when available · no camera session is started here": "نمای مشترک فقط‌خواندنی · آخرین تصویر رندرشده در صورت موجودبودن حفظ می‌شود · جلسه دوربین در اینجا آغاز نمی‌شود",
        "Opening Calibration pauses Auto Mode automatically and keeps the shared camera live for setup work.": "با باز کردن کالیبراسیون، حالت خودکار به‌طور خودکار متوقف می‌شود و دوربین مشترک برای تنظیمات زنده می‌ماند.",
        "Shared preview retained · calibration controls become available when the camera is ready": "پیش‌نمایش مشترک حفظ شده است · با آماده شدن دوربین، کنترل‌های کالیبراسیون در دسترس قرار می‌گیرند",
        "Calibration uses the same warmed camera, so no second USB camera session is opened.": "کالیبراسیون از همان دوربین آماده‌شده استفاده می‌کند؛ بنابراین نشست USB جداگانه‌ای باز نمی‌شود.",
        "Camera idle": "دوربین بیکار است",
        "X (mm)": "X (میلی‌متر)",
        "Y (mm)": "Y (میلی‌متر)",
        "ANGLE (deg)": "زاویه (درجه)",
        "GOLDEN REFERENCE": "مرجع طلایی",
        "GOLDEN REFERENCE CAPTURED": "مرجع طلایی ثبت شد",
        "MISSING": "موجود نیست",
        "No readable golden image": "تصویر طلایی قابل‌خواندن نیست",
        "BASEPLATE SCALE": "مقیاس پایه آینه",
        "Scale conversion unavailable": "تبدیل مقیاس در دسترس نیست",
        "X LIMIT": "حد X",
        "Y LIMIT / ANGLE": "حد Y / زاویه",
        "Physical tolerance values are interpreted by the vision backend.": "مقادیر تلرانس فیزیکی توسط منطق بینایی پردازش می‌شوند.",
        "AXIS": "محور",
        "APPROVED PHYSICAL LIMIT": "حد فیزیکی تأییدشده",
        "ENGINE EQUIVALENT": "معادل موتور",
        "The production engine converts recipe-specific mm/mm/deg limits using the saved calibrated px/mm scale. It does not use a hidden global default.": "موتور تولید حدود mm/mm/deg اختصاصی هر دستورالعمل را با مقیاس px/mm کالیبره‌شده ذخیره‌شده تبدیل می‌کند و از مقدار پیش‌فرض سراسری پنهان استفاده نمی‌کند.",
        "Local data & audit": "داده محلی و ممیزی",
        "Inspection history and preferences survive an application upgrade.": "سوابق بازرسی و تنظیمات پس از ارتقای برنامه حفظ می‌شوند.",
        "INSPECTION DATABASE": "پایگاه داده بازرسی",
        "PREFERENCE FILE": "فایل تنظیمات",
        "Unavailable": "در دسترس نیست",
        "PLC & HMI integration": "یکپارچه‌سازی PLC و HMI",
        "The UI is intentionally limited to a safe commissioning status.": "رابط کاربری عمداً به وضعیت ایمن راه‌اندازی محدود شده است.",
        "PLC service unavailable": "سرویس PLC در دسترس نیست",
        "VG VISTA can publish inspection data after an approved tag map and acknowledgement test. The PLC remains the owner of conveyor release, interlocks, and all machine safety.": "VG VISTA پس از تأیید نقشه تگ و آزمون تصدیق می‌تواند داده بازرسی را منتشر کند. PLC همچنان مالک آزادسازی نوار نقاله، اینترلاک‌ها و تمام ایمنی ماشین است.",
        "PLC handoff staged · configuration locked until commissioning": "ارسال به PLC آماده است · پیکربندی تا راه‌اندازی قفل می‌ماند",
    }
)
_PERSIAN_TRANSLATIONS_CASEFOLDED = MappingProxyType(
    {source.casefold(): translation for source, translation in PERSIAN_TRANSLATIONS.items()}
)

# Borkowski's break years, as used by jalaali-js.  The helper below uses
# truncation toward zero intentionally; Python's ``//`` differs for negatives.
_JALALI_BREAKS = (
    -61,
    9,
    38,
    199,
    426,
    686,
    756,
    818,
    1111,
    1181,
    1210,
    1635,
    2060,
    2097,
    2192,
    2262,
    2324,
    2394,
    2456,
    3178,
)


class JalaliCalendarError(ValueError):
    """Raised when a date falls outside the verified Solar Hijri contract."""


@dataclass(frozen=True, slots=True)
class JalaliDate:
    """A QML-serialisable Solar Hijri date, derived from a Gregorian date."""

    year: int
    month: int
    day: int

    def as_mapping(self) -> dict[str, int]:
        """Return only QML-safe primitive values."""
        return {"year": self.year, "month": self.month, "day": self.day}

    def isoformat(self) -> str:
        """Return an unlocalised, sortable Jalali ISO-like date string."""
        return f"{self.year:04d}-{self.month:02d}-{self.day:02d}"


def normalise_language(value: object) -> str:
    """Collapse supported language names and locale tags to ``en`` or ``fa``."""
    text = str(value or "").strip().casefold()
    if text in {"fa", "farsi", "persian", "فارسی"}:
        return LANGUAGE_FARSI
    if text.startswith(("fa-", "fa_", "farsi-", "farsi_", "persian-", "persian_")):
        return LANGUAGE_FARSI
    return LANGUAGE_ENGLISH


def _normalise_bool(value: object) -> bool:
    """Accept the persisted setting forms without treating ``"false"`` as true."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().casefold() in {"1", "true", "yes", "on"}
    return bool(value)


def translate(source: object, *, language: object = LANGUAGE_ENGLISH) -> str:
    """Return a reviewed translation or the exact English source as fallback."""
    text = "" if source is None else str(source)
    if normalise_language(language) != LANGUAGE_FARSI:
        return text
    return _PERSIAN_TRANSLATIONS_CASEFOLDED.get(text.casefold(), text)


def translation_info(source: object, *, language: object = LANGUAGE_ENGLISH) -> dict[str, str | bool]:
    """Return a QML-safe translation result and make fallback explicit."""
    text = "" if source is None else str(source)
    normalized_language = normalise_language(language)
    translated = normalized_language == LANGUAGE_FARSI and text.casefold() in _PERSIAN_TRANSLATIONS_CASEFOLDED
    return {
        "source": text,
        "text": translate(text, language=normalized_language),
        "language": normalized_language,
        "translated": translated,
        "fallback": normalized_language == LANGUAGE_FARSI and not translated,
    }


def localize_digits(value: object, *, language: object = LANGUAGE_ENGLISH) -> str:
    """Convert only ASCII decimal digits when Farsi presentation is selected."""
    text = "" if value is None else str(value)
    return text.translate(_PERSIAN_DIGITS) if normalise_language(language) == LANGUAGE_FARSI else text


def _trunc_div(dividend: int, divisor: int) -> int:
    """Integer division toward zero, matching Borkowski/jalaali-js semantics."""
    return dividend // divisor if dividend >= 0 else -((-dividend) // divisor)


def _mod(dividend: int, divisor: int) -> int:
    return dividend - _trunc_div(dividend, divisor) * divisor


def _nowruz(jalali_year: int) -> date:
    """Return Gregorian Nowruz for one Borkowski-model Jalali year."""
    if not _JALALI_BREAKS[0] <= jalali_year < _JALALI_BREAKS[-1]:
        raise JalaliCalendarError(
            f"Jalali year {jalali_year} is outside the Borkowski conversion range."
        )

    gregorian_year = jalali_year + 621
    leap_jalali = -14
    previous_break = _JALALI_BREAKS[0]
    jump = 0
    for current_break in _JALALI_BREAKS[1:]:
        jump = current_break - previous_break
        if jalali_year < current_break:
            break
        leap_jalali += _trunc_div(jump, 33) * 8 + _trunc_div(_mod(jump, 33), 4)
        previous_break = current_break

    years_since_break = jalali_year - previous_break
    leap_jalali += _trunc_div(years_since_break, 33) * 8 + _trunc_div(
        _mod(years_since_break, 33) + 3, 4
    )
    if _mod(jump, 33) == 4 and jump - years_since_break == 4:
        leap_jalali += 1

    leap_gregorian = _trunc_div(gregorian_year, 4) - _trunc_div(
        (_trunc_div(gregorian_year, 100) + 1) * 3, 4
    ) - 150
    return date(gregorian_year, 3, 20 + leap_jalali - leap_gregorian)


def _tehran_timezone() -> tuple[timezone | Any, str]:
    """Use the IANA zone when present; retain a deterministic modern fallback.

    Python on a stock Windows workstation may not include the IANA tz database.
    Iran has used UTC+03:30 without DST since 2023, so the fixed fallback is
    correct for current production timestamps and is disclosed in presentation
    maps.  Naive stored timestamps are never converted: they already represent
    the station's local wall-clock time.
    """
    if ZoneInfo is not None:
        try:
            return ZoneInfo("Asia/Tehran"), "Asia/Tehran"
        except ZoneInfoNotFoundError:
            pass
    return timezone(timedelta(hours=3, minutes=30), name="UTC+03:30"), "UTC+03:30"


_TEHRAN_TIMEZONE, TEHRAN_TIMEZONE_POLICY = _tehran_timezone()


def _is_aware(value: datetime) -> bool:
    return value.tzinfo is not None and value.utcoffset() is not None


def _coerce_datetime(value: date | datetime | str) -> datetime | None:
    if isinstance(value, datetime):
        return value.astimezone(_TEHRAN_TIMEZONE) if _is_aware(value) else value
    if isinstance(value, date):
        return None
    if not isinstance(value, str):
        raise ValueError("Date values must be a date, datetime, or ISO 8601 string.")

    source = value.strip()
    if not source:
        raise ValueError("Date value cannot be empty.")
    try:
        # Keep a plain ISO date as date-only instead of inventing midnight.
        date.fromisoformat(source)
        return None
    except ValueError:
        pass
    try:
        parsed = datetime.fromisoformat(source.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError("Date values must use ISO 8601 date or timestamp text.") from error
    return parsed.astimezone(_TEHRAN_TIMEZONE) if _is_aware(parsed) else parsed


def _coerce_date(value: date | datetime | str) -> date:
    if isinstance(value, datetime):
        return value.astimezone(_TEHRAN_TIMEZONE).date() if _is_aware(value) else value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        raise ValueError("Date values must be a date, datetime, or ISO 8601 string.")

    source = value.strip()
    if not source:
        raise ValueError("Date value cannot be empty.")
    try:
        return date.fromisoformat(source)
    except ValueError:
        pass
    parsed = _coerce_datetime(source)
    if parsed is None:  # Defensive: the plain-date branch returned above.
        raise ValueError("Date value cannot be empty.")
    return parsed.date()


def _source_text(value: date | datetime | str) -> str:
    """Keep string input byte-for-byte intact for the durable-value contract."""
    if isinstance(value, str):
        return value
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def gregorian_to_jalali(value: date | datetime | str) -> JalaliDate:
    """Convert a verified-range Gregorian date to a Solar Hijri date.

    The source value is read only.  ``JalaliCalendarError`` tells callers to
    retain a Gregorian presentation when the requested date is out of policy.
    """
    current = _coerce_date(value)
    if not MIN_JALALI_SOURCE_DATE <= current <= MAX_JALALI_SOURCE_DATE:
        raise JalaliCalendarError(
            "Solar Hijri display supports Gregorian dates from "
            f"{MIN_JALALI_SOURCE_DATE.isoformat()} through {MAX_JALALI_SOURCE_DATE.isoformat()}."
        )

    jalali_year = current.year - 621
    start = _nowruz(jalali_year)
    if current < start:
        jalali_year -= 1
        start = _nowruz(jalali_year)

    offset = (current - start).days
    if offset < 186:
        return JalaliDate(jalali_year, offset // 31 + 1, offset % 31 + 1)
    offset -= 186
    return JalaliDate(jalali_year, offset // 30 + 7, offset % 30 + 1)


def parse_jalali_date(value: str) -> JalaliDate:
    """Parse a typed Solar Hijri date without treating it as Gregorian text.

    Both ASCII and Persian digits are accepted.  The accepted operator input
    forms are ``YYYY/MM/DD`` and ``YYYY-MM-DD`` (with one- or two-digit month
    and day values allowed); ambiguous locale formats are intentionally
    rejected.
    """
    source = str(value or "").strip().translate(_ASCII_DIGITS)
    match = re.fullmatch(r"(\d{1,4})([/-])(\d{1,2})\2(\d{1,2})", source)
    if match is None:
        raise ValueError("Solar Hijri input must use YYYY/MM/DD or YYYY-MM-DD.")
    return JalaliDate(int(match.group(1)), int(match.group(3)), int(match.group(4)))


def jalali_to_gregorian(value: JalaliDate) -> date:
    """Convert a strict, supported Solar Hijri input to Gregorian storage date.

    This function is intended for report-range selection only.  It returns a
    new Gregorian ``date`` for a database query; it does not update a durable
    inspection timestamp or reinterpret a previously stored record.
    """
    if not isinstance(value, JalaliDate):
        raise TypeError("jalali_to_gregorian expects a JalaliDate instance.")
    if not 1 <= value.month <= 12:
        raise ValueError("Solar Hijri month must be between 1 and 12.")
    if value.day < 1:
        raise ValueError("Solar Hijri day must be at least 1.")

    start = _nowruz(value.year)
    next_start = _nowruz(value.year + 1)
    days_before_month = (
        (value.month - 1) * 31
        if value.month <= 7
        else 186 + (value.month - 7) * 30
    )
    result = start + timedelta(days=days_before_month + value.day - 1)
    if result >= next_start:
        raise ValueError("Solar Hijri day is not valid for the selected month and year.")
    if not MIN_JALALI_SOURCE_DATE <= result <= MAX_JALALI_SOURCE_DATE:
        raise JalaliCalendarError(
            "Solar Hijri input resolves outside the supported Gregorian range "
            f"{MIN_JALALI_SOURCE_DATE.isoformat()} through {MAX_JALALI_SOURCE_DATE.isoformat()}."
        )
    return result


def jalali_input_presentation(value: str) -> dict[str, str | bool]:
    """Validate a report-filter input and return a QML-safe Gregorian ISO map."""
    source = "" if value is None else str(value)
    try:
        jalali = parse_jalali_date(source)
        gregorian = jalali_to_gregorian(jalali)
    except (JalaliCalendarError, TypeError, ValueError) as error:
        return {
            "source": source,
            "jalaliIso": "",
            "gregorianIso": "",
            "valid": False,
            "error": str(error),
        }
    return {
        "source": source,
        "jalaliIso": jalali.isoformat(),
        "gregorianIso": gregorian.isoformat(),
        "valid": True,
        "error": "",
    }


def format_date(
    value: date | datetime | str,
    *,
    language: object = LANGUAGE_ENGLISH,
    use_jalali_calendar: bool = False,
    long: bool = False,
) -> str:
    """Format a Gregorian source date for an operator without mutating it."""
    current = _coerce_date(value)
    normalized_language = normalise_language(language)
    if use_jalali_calendar:
        jalali = gregorian_to_jalali(current)
        if long:
            months = _JALALI_MONTHS_FA if normalized_language == LANGUAGE_FARSI else _JALALI_MONTHS_EN
            return (
                f"{localize_digits(jalali.day, language=normalized_language)} "
                f"{months[jalali.month - 1]} "
                f"{localize_digits(jalali.year, language=normalized_language)}"
            )
        return localize_digits(
            f"{jalali.year:04d}/{jalali.month:02d}/{jalali.day:02d}",
            language=normalized_language,
        )

    if long and normalized_language == LANGUAGE_ENGLISH:
        return f"{_GREGORIAN_MONTHS_EN[current.month - 1][:3]} {current.day:02d}, {current.year:04d}"
    return localize_digits(
        f"{current.year:04d}/{current.month:02d}/{current.day:02d}",
        language=normalized_language,
    )


def format_month(
    value: date | datetime | str,
    *,
    language: object = LANGUAGE_ENGLISH,
    use_jalali_calendar: bool = False,
) -> str:
    """Return a month label using the selected presentation calendar."""
    current = _coerce_date(value)
    normalized_language = normalise_language(language)
    if use_jalali_calendar:
        jalali = gregorian_to_jalali(current)
        months = _JALALI_MONTHS_FA if normalized_language == LANGUAGE_FARSI else _JALALI_MONTHS_EN
        return f"{months[jalali.month - 1]} {localize_digits(jalali.year, language=normalized_language)}"
    if normalized_language == LANGUAGE_FARSI:
        return localize_digits(f"{current.year:04d}/{current.month:02d}", language=normalized_language)
    return f"{_GREGORIAN_MONTHS_EN[current.month - 1]} {current.year:04d}"


def calendar_month_presentation(
    anchor: object = None,
    *,
    language: object = LANGUAGE_ENGLISH,
    use_jalali_calendar: bool = False,
) -> dict[str, Any]:
    """Build a Saturday-first month grid using the active display calendar."""

    normalized_language = normalise_language(language)
    source = str(anchor or "").strip().translate(_ASCII_DIGITS)
    current = date.today()
    if source:
        try:
            first_number = int(re.split(r"[/-]", source, maxsplit=1)[0])
            if use_jalali_calendar and first_number < 1800:
                current = jalali_to_gregorian(parse_jalali_date(source))
            else:
                current = date.fromisoformat(source.replace("/", "-"))
        except (JalaliCalendarError, TypeError, ValueError):
            current = date.today()

    if use_jalali_calendar:
        jalali = gregorian_to_jalali(current)
        first = jalali_to_gregorian(JalaliDate(jalali.year, jalali.month, 1))
        next_jalali = (
            JalaliDate(jalali.year + 1, 1, 1)
            if jalali.month == 12
            else JalaliDate(jalali.year, jalali.month + 1, 1)
        )
        next_first = jalali_to_gregorian(next_jalali)
        current_month_key = (jalali.year, jalali.month)
    else:
        first = date(current.year, current.month, 1)
        next_first = (
            date(current.year + 1, 1, 1)
            if current.month == 12
            else date(current.year, current.month + 1, 1)
        )
        current_month_key = (current.year, current.month)

    previous_anchor = first - timedelta(days=1)
    grid_start = first - timedelta(days=(first.weekday() - SATURDAY_WEEK_START) % 7)
    days: list[dict[str, Any]] = []
    for offset in range(42):
        day = grid_start + timedelta(days=offset)
        if use_jalali_calendar:
            presented = gregorian_to_jalali(day)
            in_month = (presented.year, presented.month) == current_month_key
            day_number = presented.day
        else:
            in_month = (day.year, day.month) == current_month_key
            day_number = day.day
        days.append(
            {
                "isoDate": day.isoformat(),
                "inputText": format_date(
                    day,
                    language=normalized_language,
                    use_jalali_calendar=use_jalali_calendar,
                ),
                "dayText": localize_digits(day_number, language=normalized_language),
                "inMonth": in_month,
                "today": day == date.today(),
            }
        )

    weekday_names = _WEEKDAYS_FA if normalized_language == LANGUAGE_FARSI else _WEEKDAYS_EN
    weekdays = [weekday_names[(SATURDAY_WEEK_START + index) % 7] for index in range(7)]
    return {
        "anchorIso": first.isoformat(),
        "title": format_month(
            first,
            language=normalized_language,
            use_jalali_calendar=use_jalali_calendar,
        ),
        "previousAnchor": previous_anchor.isoformat(),
        "nextAnchor": next_first.isoformat(),
        "todayIso": date.today().isoformat(),
        "todayInput": format_date(
            date.today(),
            language=normalized_language,
            use_jalali_calendar=use_jalali_calendar,
        ),
        "weekdays": weekdays,
        "days": days,
    }


def format_weekday(
    value: date | datetime | str,
    *,
    language: object = LANGUAGE_ENGLISH,
    abbreviated: bool = False,
) -> str:
    """Return a weekday based on the unchanged Gregorian source weekday."""
    current = _coerce_date(value)
    names = _WEEKDAYS_FA if normalise_language(language) == LANGUAGE_FARSI else _WEEKDAYS_EN
    name = names[current.weekday()]
    return name if not abbreviated or names is _WEEKDAYS_FA else name[:3]


def format_timestamp(
    value: date | datetime | str,
    *,
    language: object = LANGUAGE_ENGLISH,
    use_jalali_calendar: bool = False,
    include_seconds: bool = True,
) -> str:
    """Present an ISO timestamp while retaining its source representation."""
    current_datetime = _coerce_datetime(value)
    date_text = format_date(
        value,
        language=language,
        use_jalali_calendar=use_jalali_calendar,
    )
    if current_datetime is None:
        return date_text
    time_format = "%H:%M:%S" if include_seconds else "%H:%M"
    time_text = localize_digits(current_datetime.strftime(time_format), language=language)
    return f"{date_text} {time_text}"


def week_bounds(value: date | datetime | str) -> tuple[date, date]:
    """Return the Saturday-through-Friday Gregorian boundaries for ``value``."""
    current = _coerce_date(value)
    start = current - timedelta(days=(current.weekday() - SATURDAY_WEEK_START) % 7)
    return start, start + timedelta(days=6)


def date_presentation(
    value: date | datetime | str,
    *,
    language: object = LANGUAGE_ENGLISH,
    use_jalali_calendar: bool = False,
) -> dict[str, str | bool]:
    """Return a primitive-only timestamp presentation map for QML models."""
    current = _coerce_date(value)
    current_datetime = _coerce_datetime(value)
    normalized_language = normalise_language(language)
    date_text = format_date(
        current,
        language=normalized_language,
        use_jalali_calendar=use_jalali_calendar,
    )
    time_text = ""
    if current_datetime is not None:
        time_text = localize_digits(current_datetime.strftime("%H:%M:%S"), language=normalized_language)
    return {
        "source": _source_text(value),
        "isoDate": current.isoformat(),
        "dateText": date_text,
        "timeText": time_text,
        "display": f"{date_text} {time_text}".rstrip(),
        "calendar": "jalali" if use_jalali_calendar else "gregorian",
        "language": normalized_language,
        "timezonePolicy": TEHRAN_TIMEZONE_POLICY if current_datetime is not None else "source-local-date",
        "valid": True,
        "fallback": False,
        "error": "",
    }


def week_presentation(
    value: date | datetime | str,
    *,
    language: object = LANGUAGE_ENGLISH,
    use_jalali_calendar: bool = False,
) -> dict[str, str | int | bool | list[str]]:
    """Return a Saturday–Friday week map with query-safe Gregorian bounds."""
    start, end = week_bounds(value)
    normalized_language = normalise_language(language)
    start_text = format_date(start, language=normalized_language, use_jalali_calendar=use_jalali_calendar)
    end_text = format_date(end, language=normalized_language, use_jalali_calendar=use_jalali_calendar)
    weekdays = _WEEKDAYS_FA if normalized_language == LANGUAGE_FARSI else _WEEKDAYS_EN
    ordered_weekdays = [weekdays[(SATURDAY_WEEK_START + index) % 7] for index in range(7)]
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "startText": start_text,
        "endText": end_text,
        "label": f"{translate('Week', language=normalized_language)} {start_text} – {end_text}",
        "weekStart": SATURDAY_WEEK_START,
        "weekEnd": FRIDAY_WEEK_END,
        "weekdays": ordered_weekdays,
        "calendar": "jalali" if use_jalali_calendar else "gregorian",
        "language": normalized_language,
        "valid": True,
        "fallback": False,
    }


class VistaLocalization(QObject):
    """Stateful QML bridge over the pure localization helpers.

    The bridge owns presentation preferences only.  Persistence remains the
    responsibility of ``VistaSettingsService`` so QML cannot claim a setting
    was saved merely because a display preference changed.
    """

    changed = Signal()

    def __init__(
        self,
        language: object = LANGUAGE_ENGLISH,
        use_jalali_calendar: bool = False,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._language = normalise_language(language)
        self._use_jalali_calendar = _normalise_bool(use_jalali_calendar)

    @Property(str, notify=changed)
    def language(self) -> str:
        return self._language

    @Property(bool, notify=changed)
    def isFarsi(self) -> bool:  # noqa: N802 - QML property spelling
        return self._language == LANGUAGE_FARSI

    @Property(bool, notify=changed)
    def useJalaliCalendar(self) -> bool:  # noqa: N802 - QML property spelling
        return self._use_jalali_calendar

    @Property(str, notify=changed)
    def calendarSystem(self) -> str:  # noqa: N802 - QML property spelling
        return "jalali" if self._use_jalali_calendar else "gregorian"

    @Property(str, notify=changed)
    def textDirection(self) -> str:  # noqa: N802 - QML property spelling
        return "rtl" if self.isFarsi else "ltr"

    @Property(int, constant=True)
    def weekStart(self) -> int:  # noqa: N802 - QML property spelling
        return SATURDAY_WEEK_START

    @Property(int, constant=True)
    def weekEnd(self) -> int:  # noqa: N802 - QML property spelling
        return FRIDAY_WEEK_END

    @Property("QVariantList", notify=changed)
    def weekdayOrder(self) -> list[str]:  # noqa: N802 - QML property spelling
        names = _WEEKDAYS_FA if self.isFarsi else _WEEKDAYS_EN
        return [names[(SATURDAY_WEEK_START + index) % 7] for index in range(7)]

    @Property(str, constant=True)
    def timestampPolicy(self) -> str:  # noqa: N802 - QML property spelling
        return "display-only; durable inspection timestamps remain Gregorian ISO values"

    @property
    def use_jalali_calendar(self) -> bool:
        """Python-friendly alias for the QML-facing calendar property."""
        return self._use_jalali_calendar

    def set_language(self, language: object) -> bool:
        """Update only in-memory display language and report whether it changed."""
        normalized = normalise_language(language)
        if normalized == self._language:
            return False
        self._language = normalized
        self.changed.emit()
        return True

    def set_use_jalali_calendar(self, enabled: bool) -> bool:
        """Update only in-memory calendar preference and report a change."""
        normalized = _normalise_bool(enabled)
        if normalized == self._use_jalali_calendar:
            return False
        self._use_jalali_calendar = normalized
        self.changed.emit()
        return True

    def update_preferences(self, *, language: object, use_jalali_calendar: bool) -> bool:
        """Synchronise this display bridge after a separately persisted setting change."""
        normalized_language = normalise_language(language)
        normalized_calendar = _normalise_bool(use_jalali_calendar)
        if (
            normalized_language == self._language
            and normalized_calendar == self._use_jalali_calendar
        ):
            return False
        self._language = normalized_language
        self._use_jalali_calendar = normalized_calendar
        self.changed.emit()
        return True

    @Slot(str, result=str)
    def tr(self, source: object) -> str:
        """QML-compatible translation shorthand with source-text fallback."""
        return translate(source, language=self._language)

    def digits(self, value: object) -> str:
        return localize_digits(value, language=self._language)

    def format_date(self, value: date | datetime | str, *, long: bool = False) -> str:
        return format_date(
            value,
            language=self._language,
            use_jalali_calendar=self._use_jalali_calendar,
            long=long,
        )

    def format_timestamp(self, value: date | datetime | str, *, include_seconds: bool = True) -> str:
        return format_timestamp(
            value,
            language=self._language,
            use_jalali_calendar=self._use_jalali_calendar,
            include_seconds=include_seconds,
        )

    def calendar_month(self, anchor: object = None) -> dict[str, Any]:
        return calendar_month_presentation(
            anchor,
            language=self._language,
            use_jalali_calendar=self._use_jalali_calendar,
        )

    def date_presentation(self, value: date | datetime | str) -> dict[str, str | bool]:
        return date_presentation(
            value,
            language=self._language,
            use_jalali_calendar=self._use_jalali_calendar,
        )

    def week_presentation(self, value: date | datetime | str) -> dict[str, str | int | bool | list[str]]:
        return week_presentation(
            value,
            language=self._language,
            use_jalali_calendar=self._use_jalali_calendar,
        )

    def jalali_input_presentation(self, value: str) -> dict[str, str | bool]:
        """Validate a typed Jalali report boundary without persisting it."""
        return jalali_input_presentation(value)

    @Slot(str, result=bool)
    def setLanguage(self, language: str) -> bool:  # noqa: N802 - QML invokable spelling
        return self.set_language(language)

    @Slot(bool, result=bool)
    def setUseJalaliCalendar(self, enabled: bool) -> bool:  # noqa: N802 - QML invokable spelling
        return self.set_use_jalali_calendar(enabled)

    @Slot(str, bool, result=bool)
    def updatePreferences(self, language: str, use_jalali_calendar: bool) -> bool:  # noqa: N802
        return self.update_preferences(
            language=language,
            use_jalali_calendar=use_jalali_calendar,
        )

    @Slot(str, result=str)
    def translate(self, source: str) -> str:
        return self.tr(source)

    @Slot(str, result=str)
    def qmlTr(self, source: str) -> str:  # noqa: N802 - avoids conflict with Qt's own tr in QML consumers
        return self.tr(source)

    @Slot(str, result="QVariantMap")
    def translationInfo(self, source: str) -> dict[str, str | bool]:  # noqa: N802
        return translation_info(source, language=self._language)

    @Slot(str, result=str)
    def formatDigits(self, value: str) -> str:  # noqa: N802
        return self.digits(value)

    @Slot(str, result="QVariantMap")
    def jalaliInputPresentation(self, value: str) -> dict[str, str | bool]:  # noqa: N802
        return self.jalali_input_presentation(value)

    @Slot(str, result=str)
    def jalaliToGregorianIso(self, value: str) -> str:  # noqa: N802
        """Return a query-safe ISO boundary or ``""`` when validation fails."""
        presentation = self.jalali_input_presentation(value)
        return str(presentation["gregorianIso"]) if presentation["valid"] else ""

    @Slot(str, result=str)
    @Slot(str, bool, result=str)
    def formatDate(self, value: str, long: bool = False) -> str:  # noqa: N802,A003 - QML API
        try:
            return self.format_date(value, long=long)
        except (JalaliCalendarError, ValueError):
            # A short, unaltered source string is safer than an exception in a
            # production QML binding.  ``datePresentation`` exposes the error.
            return _source_text(value)

    @Slot(str, result=str)
    def formatMonth(self, value: str) -> str:  # noqa: N802
        try:
            return format_month(
                value,
                language=self._language,
                use_jalali_calendar=self._use_jalali_calendar,
            )
        except (JalaliCalendarError, ValueError):
            return _source_text(value)

    @Slot(str, result="QVariantMap")
    def calendarMonth(self, anchor: str) -> dict[str, Any]:  # noqa: N802
        return self.calendar_month(anchor)

    @Slot(str, result=str)
    def formatWeekday(self, value: str) -> str:  # noqa: N802
        try:
            return format_weekday(value, language=self._language)
        except ValueError:
            return _source_text(value)

    @Slot(str, result=str)
    @Slot(str, bool, result=str)
    def formatTimestamp(self, value: str, include_seconds: bool = True) -> str:  # noqa: N802
        try:
            return self.format_timestamp(value, include_seconds=include_seconds)
        except (JalaliCalendarError, ValueError):
            return _source_text(value)

    @Slot(str, result="QVariantMap")
    def datePresentation(self, value: str) -> dict[str, str | bool]:  # noqa: N802
        try:
            return self.date_presentation(value)
        except JalaliCalendarError as error:
            # We can still present a valid Gregorian date and identify why the
            # requested Jalali calendar was not used.
            try:
                fallback = date_presentation(value, language=self._language, use_jalali_calendar=False)
            except ValueError:
                fallback = {
                    "source": _source_text(value),
                    "isoDate": "",
                    "dateText": _source_text(value),
                    "timeText": "",
                    "display": _source_text(value),
                    "calendar": "unavailable",
                    "language": self._language,
                    "timezonePolicy": "unavailable",
                    "valid": False,
                    "fallback": True,
                    "error": str(error),
                }
            else:
                fallback["fallback"] = True
                fallback["error"] = str(error)
            return fallback
        except ValueError as error:
            source = _source_text(value)
            return {
                "source": source,
                "isoDate": "",
                "dateText": source,
                "timeText": "",
                "display": source,
                "calendar": "unavailable",
                "language": self._language,
                "timezonePolicy": "unavailable",
                "valid": False,
                "fallback": True,
                "error": str(error),
            }

    @Slot(str, result="QVariantMap")
    def weekPresentation(self, value: str) -> dict[str, str | int | bool | list[str]]:  # noqa: N802
        try:
            return self.week_presentation(value)
        except JalaliCalendarError as error:
            try:
                fallback = week_presentation(value, language=self._language, use_jalali_calendar=False)
            except ValueError:
                source = _source_text(value)
                return {
                    "start": "",
                    "end": "",
                    "startText": source,
                    "endText": source,
                    "label": source,
                    "weekStart": SATURDAY_WEEK_START,
                    "weekEnd": FRIDAY_WEEK_END,
                    "weekdays": self.weekdayOrder,
                    "calendar": "unavailable",
                    "language": self._language,
                    "valid": False,
                    "fallback": True,
                    "error": str(error),
                }
            fallback["fallback"] = True
            fallback["error"] = str(error)
            return fallback
        except ValueError as error:
            source = _source_text(value)
            return {
                "start": "",
                "end": "",
                "startText": source,
                "endText": source,
                "label": source,
                "weekStart": SATURDAY_WEEK_START,
                "weekEnd": FRIDAY_WEEK_END,
                "weekdays": self.weekdayOrder,
                "calendar": "unavailable",
                "language": self._language,
                "valid": False,
                "fallback": True,
                "error": str(error),
            }
