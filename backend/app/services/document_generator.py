import html
import os
from datetime import date, datetime
from typing import Any, List, Optional


def xml_escape(value: Any) -> str:
    """Экранирует спецсимволы XML для безопасного использования в Flowable Paragraph ReportLab."""
    if value is None:
        return ""
    return html.escape(str(value))
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    HRFlowable,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.models.invoice import Invoice, InvoiceStatus
from app.models.order import Order, OrderItem, OrderStatus, RentalMode
from app.services.pricing import hourly_end_time


def rental_period_text(item: OrderItem, *, short: bool = False) -> str:
    """Период аренды для печатных документов (смена или часы)."""
    date_fmt = "%d.%m.%y" if short else "%d.%m.%Y"
    if item.rental_mode == RentalMode.HOURLY and item.start_time and item.hours_count:
        end_time = hourly_end_time(item.start_time, item.hours_count)
        return (
            f"{item.start_date.strftime(date_fmt)} "
            f"{item.start_time.strftime('%H:%M')}–{end_time.strftime('%H:%M')}"
        )
    if short:
        return f"{item.start_date.strftime(date_fmt)} - {item.end_date.strftime(date_fmt)}"
    return f"с {item.start_date.strftime(date_fmt)} по {item.end_date.strftime(date_fmt)}"


def rental_quantity(item: OrderItem) -> tuple[str, int]:
    """Единица измерения и количество для таблицы услуг."""
    if item.rental_mode == RentalMode.HOURLY:
        return "час", int(item.hours_count or 0)
    return "смена", int(item.shifts_count)


# Банковские реквизиты ООО «СпецТехАренда» (ЗАО «Альфа-Банк»)
COMPANY_NAME = "ООО «СпецТехАренда»"
COMPANY_FULL_NAME = "Общество с ограниченной ответственностью «СпецТехАренда»"
COMPANY_UNP = "193789456"
COMPANY_OKPO = "504892145000"
COMPANY_ADDRESS = "220030, Республика Беларусь, г. Минск, ул. Ленина, д. 25, офис 410"
COMPANY_PHONE = "+375 (17) 388-77-99"
COMPANY_BANK_NAME = "ЗАО «Альфа-Банк»"
COMPANY_BANK_BIK = "ALFABY2X"
COMPANY_IBAN = "BY45 ALFA 3012 1937 8945 6000 0933"
COMPANY_DIRECTOR = "Чижик Никита Русланович"

# Настройка шрифтов для кириллицы
FONT_NAME = "Arial"
FONT_BOLD = "Arial-Bold"

def init_fonts():
    """Регистрация шрифтов с поддержкой кириллицы (Windows/Linux fallback)."""
    try:
        pdfmetrics.getFont(FONT_NAME)
        return
    except KeyError:
        pass

    windows_arial = "C:/Windows/Fonts/arial.ttf"
    windows_arial_bd = "C:/Windows/Fonts/arialbd.ttf"
    linux_dejavu = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    linux_dejavu_bd = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

    if os.path.exists(windows_arial):
        pdfmetrics.registerFont(TTFont(FONT_NAME, windows_arial))
        pdfmetrics.registerFont(TTFont(FONT_BOLD, windows_arial_bd if os.path.exists(windows_arial_bd) else windows_arial))
    elif os.path.exists(linux_dejavu):
        pdfmetrics.registerFont(TTFont(FONT_NAME, linux_dejavu))
        pdfmetrics.registerFont(TTFont(FONT_BOLD, linux_dejavu_bd if os.path.exists(linux_dejavu_bd) else linux_dejavu))
    else:
        # Fallback to standard Helvetica (warning: Latin only)
        pass

init_fonts()


def get_styles():
    """Формирование типовых стилей документа согласно СТБ 6.38-2016."""
    styles = getSampleStyleSheet()

    title_style = ParagraphStyle(
        "DocTitle",
        fontName=FONT_BOLD,
        fontSize=13,
        leading=16,
        alignment=1,  # Center
        spaceAfter=10
    )
    subtitle_style = ParagraphStyle(
        "DocSubtitle",
        fontName=FONT_NAME,
        fontSize=10,
        leading=13,
        alignment=1,
        spaceAfter=12
    )
    body_style = ParagraphStyle(
        "DocBody",
        fontName=FONT_NAME,
        fontSize=9,
        leading=12,
        alignment=4,  # Justify
        firstLineIndent=15,
        spaceAfter=6
    )
    bold_body = ParagraphStyle(
        "DocBoldBody",
        fontName=FONT_BOLD,
        fontSize=9,
        leading=12,
        spaceAfter=4
    )
    table_text = ParagraphStyle(
        "DocTableText",
        fontName=FONT_NAME,
        fontSize=8,
        leading=10
    )
    table_header = ParagraphStyle(
        "DocTableHeader",
        fontName=FONT_BOLD,
        fontSize=8,
        leading=10,
        alignment=1
    )
    small_text = ParagraphStyle(
        "DocSmall",
        fontName=FONT_NAME,
        fontSize=7.5,
        leading=9.5,
        alignment=1
    )

    return {
        "title": title_style,
        "subtitle": subtitle_style,
        "body": body_style,
        "bold": bold_body,
        "table_text": table_text,
        "table_header": table_header,
        "small": small_text
    }


def rubles_in_words(amount: float) -> str:
    """Упрощенное преобразование суммы в формат 'X руб. Y коп.'."""
    rub = int(amount)
    kop = int(round((amount - rub) * 100))
    return f"{rub} бел. руб. {kop:02d} коп."


def generate_contract_pdf(order: Order, output_path: str) -> str:
    """
    Генерация официального двустороннего Договора аренды спецтехники (PDF).
    Соответствует Главе 34 ГК Республики Беларусь и СТБ 6.38-2016.
    """
    init_fonts()
    styles = get_styles()

    # Поля страницы А4 по СТБ: левое 25 мм, правое 10 мм, верх/низ 15 мм
    doc = SimpleDocTemplate(
        output_path,
        pagesize=A4,
        leftMargin=25 * 2.834,
        rightMargin=10 * 2.834,
        topMargin=15 * 2.834,
        bottomMargin=15 * 2.834
    )
    story = []

    # 1. Заголовок договора
    contract_num = xml_escape(order.contract_number or f"АР-{order.order_number}")
    contract_dt_src = order.contract_date or order.created_at or datetime.now()
    contract_dt = contract_dt_src.strftime("%d.%m.%Y")
    order_year = contract_dt_src.year
    client_name = xml_escape(order.client_legal_name or (order.user.full_name_or_company if order.user else "Заказчик"))
    signatory_name = xml_escape(order.client_signatory_name or "уполномоченного представителя")
    signatory_basis = xml_escape(order.client_signatory_basis or "Устава")
    site_address = xml_escape(order.site_address or "г. Минск")

    story.append(Paragraph(f"ДОГОВОР АРЕНДЫ СТРОИТЕЛЬНОЙ И СПЕЦИАЛЬНОЙ ТЕХНИКИ № {contract_num}", styles["title"]))
    
    # Шапка: г. Минск и Дата
    header_data = [
        [Paragraph("г. Минск", styles["bold"]), Paragraph(f"«{contract_dt[:2]}» {contract_dt[3:5]} {order_year} г.", styles["table_header"])]
    ]
    t_head = Table(header_data, colWidths=["50%", "50%"])
    t_head.setStyle(TableStyle([("ALIGN", (1, 0), (1, 0), "RIGHT"), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(t_head)
    story.append(Spacer(1, 8))

    # Преамбула
    preamble = (
        f"{COMPANY_FULL_NAME}, именуемое в дальнейшем «Арендодатель», в лице директора {COMPANY_DIRECTOR}, "
        f"действующего на основании Устава, с одной стороны, и {client_name}, именуемое в дальнейшем «Арендатор», "
        f"в лице {signatory_name}, действующего на основании "
        f"{signatory_basis}, с другой стороны, заключили настоящий Договор о нижеследующем:"
    )
    story.append(Paragraph(preamble, styles["body"]))
    story.append(Spacer(1, 4))

    # Раздел 1. Предмет договора
    story.append(Paragraph("1. ПРЕДМЕТ ДОГОВОРА", styles["bold"]))
    p1 = (
        "1.1. Арендодатель обязуется предоставить Арендатору за плату во временное владение и пользование "
        "строительную и специальную технику (далее — «Техника»), указанную в Спецификации (п. 1.2), для выполнения "
        f"работ на строительном объекте Арендатора по адресу: <b>{site_address}</b>."
    )
    story.append(Paragraph(p1, styles["body"]))

    # Спецификация техники (таблица)
    table_data = [
        [
            Paragraph("№", styles["table_header"]),
            Paragraph("Наименование модели техники", styles["table_header"]),
            Paragraph("Период аренды", styles["table_header"]),
            Paragraph("Кол-во", styles["table_header"]),
            Paragraph("Режим работы", styles["table_header"]),
            Paragraph("Доставка", styles["table_header"]),
            Paragraph("Сумма с НДС, BYN", styles["table_header"]),
        ]
    ]

    for idx, it in enumerate(order.items, start=1):
        op_text = "Без оператора" if it.without_operator else "С экипажем"
        deliv_val = getattr(it.delivery_type_snapshot, "value", it.delivery_type_snapshot)
        deliv_text = "Трал" if deliv_val == "LOWBOY_TRAILER" else "Своим ходом"
        equip_name = it.equipment.name if it.equipment else f"Техника #{it.equipment_id}"
        table_data.append([
            Paragraph(str(idx), styles["small"]),
            Paragraph(equip_name, styles["table_text"]),
            Paragraph(rental_period_text(it, short=True), styles["small"]),
            Paragraph(f"{rental_quantity(it)[1]} {rental_quantity(it)[0]}", styles["small"]),
            Paragraph(op_text, styles["small"]),
            Paragraph(deliv_text, styles["small"]),
            Paragraph(f"{it.total_item_price:.2f}", styles["small"]),
        ])

    t_spec = Table(table_data, colWidths=[20, 160, 75, 45, 75, 60, 65])
    t_spec.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F0F4F8")),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#B0BEC5")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (0, 0), (-1, 0), "CENTER"),
        ("ALIGN", (0, 1), (0, -1), "CENTER"),
        ("ALIGN", (3, 1), (3, -1), "CENTER"),
        ("ALIGN", (6, 1), (6, -1), "RIGHT"),
    ]))
    story.append(t_spec)
    story.append(Spacer(1, 6))

    # Раздел 2. Доставка и приёмка на объекте
    story.append(Paragraph("2. ПОРЯДОК ДОСТАВКИ, ПРИЁМКИ И ЭКСПЛУАТАЦИИ", styles["bold"]))
    foreman_contract = xml_escape(order.site_foreman_name or order.contact_name)
    foreman_phone = xml_escape(order.site_foreman_phone or order.contact_phone)
    p2 = (
        f"2.1. Доставка техники на объект осуществляется к сроку: <b>{order.delivery_datetime.strftime('%d.%m.%Y %H:%M')}</b>. "
        "Передача техники на стройплощадке оформляется двусторонним <b>Актом приёма-передачи спецтехники</b>, подписываемым "
        f"уполномоченным лицом Арендатора на объекте: {foreman_contract} (тел. {foreman_phone}).<br/>"
        "2.2. При приёмке стороны фиксируют показания счётчика моточасов и остаток топлива в баке. "
        "При аренде без оператора Арендатор гарантирует допуск к управлению только лиц, имеющих удостоверение машиниста соответствующей категории.<br/>"
        "2.3. Продолжительность рабочей смены составляет 8 (восемь) часов. Учёт фактически отработанного времени ведётся в сменном рапорте (ЭСМ-3)."
    )
    story.append(Paragraph(p2, styles["body"]))

    # Раздел 3. Стоимость и порядок расчетов
    story.append(Paragraph("3. СТОИМОСТЬ И ПОРЯДОК РАСЧЕТОВ", styles["bold"]))
    vat_val = round(order.total_cost * 20 / 120, 2)
    without_vat = round(order.total_cost - vat_val, 2)
    p3 = (
        f"3.1. Общая стоимость аренды и услуг доставки по настоящему Договору составляет: <b>{order.total_cost:.2f} BYN</b> "
        f"({rubles_in_words(order.total_cost)}), в том числе НДС (20%) — <b>{vat_val:.2f} BYN</b>.<br/>"
        "3.2. Оплата производится Арендатором на основании Счёта в безналичном порядке на расчётный счёт Арендодателя в ЗАО «Альфа-Банк»."
    )
    story.append(Paragraph(p3, styles["body"]))

    # Раздел 4. Ответственность сторон и возврат
    story.append(Paragraph("4. ОТВЕТСТВЕННОСТЬ СТОРОН И ВОЗВРАТ ТЕХНИКИ", styles["bold"]))
    p4 = (
        "4.1. В соответствии со статьями 603–618 ГК Республики Беларусь стороны несут ответственность за неисполнение обязательств. "
        "Арендатор обязан вернуть Технику в чистом виде и исправном техническом состоянии с учётом нормального износа.<br/>"
        "4.2. По окончании аренды составляется двусторонний Акт возврата техники и Акт сдачи-приемки оказанных услуг."
    )
    story.append(Paragraph(p4, styles["body"]))
    story.append(Spacer(1, 8))

    # Раздел 5. Адреса, реквизиты и подписи сторон
    story.append(Paragraph("5. АДРЕСА, РЕКВИЗИТЫ И ПОДПИСИ СТОРОН", styles["bold"]))
    
    unp_client = xml_escape(order.client_unp or (order.user.unp if order.user and order.user.unp else "—"))
    addr_client = xml_escape(order.client_legal_address or order.site_address or "г. Минск")
    bank_client = xml_escape(order.client_bank_name or "Не указан")
    bik_client = xml_escape(order.client_bank_bik or "—")
    iban_client = xml_escape(order.client_iban or "Не указан (уточняется при оформлении)")
    phone_client = xml_escape(order.contact_phone or "—")
    signatory_client = xml_escape(order.client_signatory_name or order.contact_name or "Заказчик")

    t_parties_data = [
        [
            Paragraph("<b>АРЕНДОДАТЕЛЬ:</b>", styles["bold"]),
            Paragraph("<b>АРЕНДАТОР:</b>", styles["bold"]),
        ],
        [
            Paragraph(
                f"<b>{COMPANY_FULL_NAME}</b><br/>"
                f"УНП: {COMPANY_UNP}, ОКПО: {COMPANY_OKPO}<br/>"
                f"Юр. адрес: {COMPANY_ADDRESS}<br/>"
                f"Тел.: {COMPANY_PHONE}<br/>"
                f"Банк: <b>{COMPANY_BANK_NAME}</b><br/>"
                f"БИК: <b>{COMPANY_BANK_BIK}</b><br/>"
                f"Р/с (IBAN): <b>{COMPANY_IBAN}</b><br/><br/>"
                f"Директор: ___________ / {COMPANY_DIRECTOR} /<br/>"
                f"М.П.",
                styles["table_text"]
            ),
            Paragraph(
                f"<b>{client_name}</b><br/>"
                f"УНП: {unp_client}<br/>"
                f"Юр. адрес: {addr_client}<br/>"
                f"Тел.: {phone_client}<br/>"
                f"Банк: <b>{bank_client}</b><br/>"
                f"БИК: <b>{bik_client}</b><br/>"
                f"Р/с (IBAN): <b>{iban_client}</b><br/><br/>"
                f"Руководитель: ___________ / {signatory_client} /<br/>"
                f"М.П.",
                styles["table_text"]
            )
        ]
    ]
    t_parties = Table(t_parties_data, colWidths=["50%", "50%"])
    t_parties.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#B0BEC5")),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F0F4F8")),
    ]))
    story.append(t_parties)

    doc.build(story)
    return output_path


def item_work_total(item: OrderItem) -> float:
    """Стоимость работы по позиции без доставки (смена или часы)."""
    if item.rental_mode == RentalMode.HOURLY:
        return float(item.hours_cost or 0)
    return float(item.shifts_count or 0) * float(item.price_per_shift_snapshot or 0)


def item_unit_price(item: OrderItem) -> float:
    """Цена за единицу (час или смена) по зафиксированному тарифу."""
    if item.rental_mode == RentalMode.HOURLY:
        return float(item.price_per_hour_snapshot or 0)
    return float(item.price_per_shift_snapshot or 0)


def item_mode_text(item: OrderItem) -> str:
    return "По часам" if item.rental_mode == RentalMode.HOURLY else "Смена 8 ч"


def generate_offer_pdf(order: Order, output_path: str) -> str:
    """
    Генерация оферты на аренду спецтехники для физического лица (PDF).
    Публичная оферта: акцепт — предоплата 100%, без УНП и закрывающих документов.
    """
    init_fonts()
    styles = get_styles()

    doc = SimpleDocTemplate(
        output_path,
        pagesize=A4,
        leftMargin=20 * 2.834,
        rightMargin=10 * 2.834,
        topMargin=15 * 2.834,
        bottomMargin=15 * 2.834
    )
    story = []

    offer_num = xml_escape(f"ОФ-{order.order_number}")
    created = order.created_at or datetime.now()
    offer_date = created.strftime("%d.%m.%Y")
    client_name = xml_escape(
        order.client_legal_name or (order.user.full_name_or_company if order.user else "Заказчик")
    )
    client_phone = xml_escape(order.contact_phone or (order.user.phone if order.user else "—"))
    site_address = xml_escape(order.site_address or "г. Минск")
    delivery_dt = order.delivery_datetime.strftime("%d.%m.%Y %H:%M") if order.delivery_datetime else "—"
    total = float(order.total_cost or 0)
    vat_val = round(total * 20 / 120, 2)

    story.append(Paragraph(f"ОФЕРТА НА АРЕНДУ СПЕЦТЕХНИКИ № {offer_num}", styles["title"]))
    story.append(Paragraph(
        "Публичная оферта о заключении договора аренды техники с физическим лицом",
        styles["subtitle"]
    ))

    head = Table(
        [[Paragraph("г. Минск", styles["bold"]), Paragraph(f"«{offer_date[:2]}» {offer_date[3:5]} {created.year} г.", styles["table_header"])]],
        colWidths=["50%", "50%"]
    )
    head.setStyle(TableStyle([("ALIGN", (1, 0), (1, 0), "RIGHT"), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(head)
    story.append(Spacer(1, 8))

    requisites = [
        [Paragraph("<b>Арендодатель:</b>", styles["table_header"]), Paragraph(f"<b>{COMPANY_FULL_NAME}</b>, УНП: {COMPANY_UNP}", styles["table_text"])],
        [Paragraph("<b>Адрес и телефон:</b>", styles["table_header"]), Paragraph(f"{COMPANY_ADDRESS}; тел. {COMPANY_PHONE}", styles["table_text"])],
        [Paragraph("<b>Арендатор (физлицо):</b>", styles["table_header"]), Paragraph(f"<b>{client_name}</b>, тел.: {client_phone}", styles["table_text"])],
        [Paragraph("<b>Объект:</b>", styles["table_header"]), Paragraph(site_address, styles["table_text"])],
        [Paragraph("<b>Подача техники:</b>", styles["table_header"]), Paragraph(delivery_dt, styles["table_text"])],
    ]
    t_req = Table(requisites, colWidths=[130, 380])
    t_req.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#B0BEC5")),
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F0F4F8")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    story.append(t_req)
    story.append(Spacer(1, 10))

    story.append(Paragraph("1. ПРЕДМЕТ ОФЕРТЫ", styles["bold"]))
    story.append(Paragraph(
        "1.1. Арендодатель предоставляет Арендатору во временное пользование строительную и специальную "
        f"технику с экипажем для работ на объекте по адресу: <b>{site_address}</b>.<br/>"
        "1.2. Режим работы по каждой позиции указан в таблице: смена — 8 часов работы, почасовой режим — "
        "от 2 до 12 часов в пределах одного дня, с 08:00 до 20:00. В оплачиваемое время входит только "
        "работа на объекте; подача техники оплачивается отдельно.<br/>"
        "1.3. Заказ считается принятым после подтверждения занятости диспетчером и поступления предоплаты.",
        styles["body"]
    ))
    story.append(Spacer(1, 4))

    table_data = [[
        Paragraph("№", styles["table_header"]),
        Paragraph("Техника", styles["table_header"]),
        Paragraph("Режим", styles["table_header"]),
        Paragraph("Период / время", styles["table_header"]),
        Paragraph("Кол-во", styles["table_header"]),
        Paragraph("Цена, BYN", styles["table_header"]),
        Paragraph("Сумма, BYN", styles["table_header"]),
    ]]

    for idx, it in enumerate(order.items, start=1):
        equip_name = xml_escape(it.equipment.name if it.equipment else f"Техника #{it.equipment_id}")
        unit, quantity = rental_quantity(it)
        table_data.append([
            Paragraph(str(idx), styles["small"]),
            Paragraph(equip_name, styles["table_text"]),
            Paragraph(item_mode_text(it), styles["small"]),
            Paragraph(rental_period_text(it, short=True), styles["small"]),
            Paragraph(f"{quantity} {unit}", styles["small"]),
            Paragraph(f"{item_unit_price(it):.2f}", styles["small"]),
            Paragraph(f"{item_work_total(it):.2f}", styles["small"]),
        ])
        if float(it.delivery_price_snapshot or 0) > 0:
            deliv_val = getattr(it.delivery_type_snapshot, "value", it.delivery_type_snapshot)
            deliv_text = "трал" if deliv_val == "LOWBOY_TRAILER" else "своим ходом"
            table_data.append([
                Paragraph("", styles["small"]),
                Paragraph(f"Доставка: {equip_name} ({deliv_text})", styles["table_text"]),
                Paragraph("Подача", styles["small"]),
                Paragraph(delivery_dt, styles["small"]),
                Paragraph("1 рейс", styles["small"]),
                Paragraph(f"{float(it.delivery_price_snapshot):.2f}", styles["small"]),
                Paragraph(f"{float(it.delivery_price_snapshot):.2f}", styles["small"]),
            ])

    table_data.append([
        Paragraph("", styles["small"]),
        Paragraph("<b>ИТОГО:</b>", styles["table_header"]),
        Paragraph("", styles["small"]),
        Paragraph("", styles["small"]),
        Paragraph("", styles["small"]),
        Paragraph("", styles["small"]),
        Paragraph(f"<b>{total:.2f}</b>", styles["small"]),
    ])

    t_items = Table(table_data, colWidths=[20, 165, 60, 105, 55, 55, 60])
    t_items.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#B0BEC5")),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F0F4F8")),
        ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#E2E8F0")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (0, 0), (0, -1), "CENTER"),
        ("ALIGN", (4, 1), (-1, -1), "RIGHT"),
    ]))
    story.append(t_items)
    story.append(Spacer(1, 8))

    story.append(Paragraph("2. СТОИМОСТЬ И ОПЛАТА", styles["bold"]))
    story.append(Paragraph(
        f"2.1. Общая стоимость по оферте составляет: <b>{total:.2f} BYN</b> "
        f"({rubles_in_words(total)}), в том числе НДС 20% — <b>{vat_val:.2f} BYN</b>.<br/>"
        "2.2. Оплата производится физическим лицом в размере <b>100% предоплаты</b> после подтверждения "
        "заказа диспетчером. Акцептом настоящей оферты является факт оплаты.<br/>"
        "2.3. Оплата принимается банковской картой или через систему «Расчёт» (ЕРИП). Чек об оплате "
        "формируется автоматически и доступен в личном кабинете.<br/>"
        "2.4. Закрывающие документы (счёт, акт) физическому лицу не выставляются; подтверждением "
        "оказания услуг служат настоящая оферта и чек.",
        styles["body"]
    ))
    story.append(Spacer(1, 8))

    story.append(Paragraph("3. ПРОЧИЕ УСЛОВИЯ", styles["bold"]))
    story.append(Paragraph(
        "3.1. Арендатор обязуется обеспечить доступ техники на объект и безопасные условия работ.<br/>"
        "3.2. При отказе от заказа до подачи техники предоплата возвращается в полном объёме.<br/>"
        "3.3. Оферта действует до момента исполнения обязательств сторонами.",
        styles["body"]
    ))
    story.append(Spacer(1, 14))

    sign = Table([[
        Paragraph(
            f"<b>Арендодатель:</b><br/><br/>{COMPANY_NAME}<br/>"
            f"Директор ____________ / {COMPANY_DIRECTOR} /<br/>М.П.",
            styles["table_text"]
        ),
        Paragraph(
            f"<b>Арендатор:</b><br/><br/>{client_name}<br/>"
            f"Тел.: {client_phone}<br/><br/>Подпись ____________",
            styles["table_text"]
        ),
    ]], colWidths=["50%", "50%"])
    sign.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#B0BEC5")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    story.append(sign)

    doc.build(story)
    return output_path


def generate_receipt_pdf(order: Order, output_path: str) -> str:
    """
    Генерация чека о предоплате для физического лица (PDF).
    Подтверждает получение 100% предоплаты по заказу.
    """
    init_fonts()
    styles = get_styles()

    doc = SimpleDocTemplate(
        output_path,
        pagesize=A4,
        leftMargin=20 * 2.834,
        rightMargin=10 * 2.834,
        topMargin=15 * 2.834,
        bottomMargin=15 * 2.834
    )
    story = []

    receipt_num = xml_escape(f"ЧК-{order.order_number}")
    created = order.created_at or datetime.now()
    receipt_date = created.strftime("%d.%m.%Y %H:%M")
    client_name = xml_escape(
        order.client_legal_name or (order.user.full_name_or_company if order.user else "Плательщик")
    )
    client_phone = xml_escape(order.contact_phone or (order.user.phone if order.user else "—"))
    total = float(order.total_cost or 0)
    vat_val = round(total * 20 / 120, 2)

    paid = order.status in (OrderStatus.IN_PROGRESS, OrderStatus.COMPLETED) or any(
        invoice.status == InvoiceStatus.PAID for invoice in (order.invoices or [])
    )
    title = "ЧЕК ОБ ОПЛАТЕ (ПРЕДОПЛАТА)" if paid else "ЧЕК НА ПРЕДОПЛАТУ (К ОПЛАТЕ)"
    status_text = "<b>Предоплата 100% получена</b>" if paid else "<b>К оплате: предоплата 100%</b>"

    story.append(Paragraph(f"{title} № {receipt_num}", styles["title"]))
    story.append(Paragraph(f"от {receipt_date}", styles["subtitle"]))

    head_data = [
        [Paragraph("<b>Получатель:</b>", styles["table_header"]), Paragraph(f"<b>{COMPANY_FULL_NAME}</b>, УНП: {COMPANY_UNP}", styles["table_text"])],
        [Paragraph("<b>Плательщик:</b>", styles["table_header"]), Paragraph(f"<b>{client_name}</b>, тел.: {client_phone}", styles["table_text"])],
        [Paragraph("<b>Основание:</b>", styles["table_header"]), Paragraph(f"Заказ № {xml_escape(order.order_number)} (оферта ОФ-{xml_escape(order.order_number)})", styles["table_text"])],
        [Paragraph("<b>Способ оплаты:</b>", styles["table_header"]), Paragraph("Банковская карта / ЕРИП", styles["table_text"])],
        [Paragraph("<b>Статус:</b>", styles["table_header"]), Paragraph(status_text, styles["table_text"])],
    ]
    t_head = Table(head_data, colWidths=[130, 380])
    t_head.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#B0BEC5")),
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F0F4F8")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    story.append(t_head)
    story.append(Spacer(1, 10))

    table_data = [[
        Paragraph("№", styles["table_header"]),
        Paragraph("Наименование", styles["table_header"]),
        Paragraph("Кол-во", styles["table_header"]),
        Paragraph("Цена, BYN", styles["table_header"]),
        Paragraph("Сумма, BYN", styles["table_header"]),
    ]]

    for idx, it in enumerate(order.items, start=1):
        equip_name = xml_escape(it.equipment.name if it.equipment else f"Техника #{it.equipment_id}")
        unit, quantity = rental_quantity(it)
        table_data.append([
            Paragraph(str(idx), styles["small"]),
            Paragraph(
                f"Аренда: {equip_name} ({item_mode_text(it).lower()}, {rental_period_text(it, short=True)})",
                styles["table_text"]
            ),
            Paragraph(f"{quantity} {unit}", styles["small"]),
            Paragraph(f"{item_unit_price(it):.2f}", styles["small"]),
            Paragraph(f"{item_work_total(it):.2f}", styles["small"]),
        ])
        if float(it.delivery_price_snapshot or 0) > 0:
            table_data.append([
                Paragraph("", styles["small"]),
                Paragraph(f"Доставка на объект: {equip_name}", styles["table_text"]),
                Paragraph("1 рейс", styles["small"]),
                Paragraph(f"{float(it.delivery_price_snapshot):.2f}", styles["small"]),
                Paragraph(f"{float(it.delivery_price_snapshot):.2f}", styles["small"]),
            ])

    table_data.append([
        Paragraph("", styles["small"]),
        Paragraph("<b>ИТОГО К ОПЛАТЕ:</b>", styles["table_header"]),
        Paragraph("", styles["small"]),
        Paragraph("", styles["small"]),
        Paragraph(f"<b>{total:.2f}</b>", styles["small"]),
    ])

    t_items = Table(table_data, colWidths=[20, 310, 65, 60, 65])
    t_items.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#B0BEC5")),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F0F4F8")),
        ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#E2E8F0")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (0, 0), (0, -1), "CENTER"),
        ("ALIGN", (2, 1), (-1, -1), "RIGHT"),
    ]))
    story.append(t_items)
    story.append(Spacer(1, 10))

    story.append(Paragraph(
        (f"Оплачено: <b>{total:.2f} BYN</b> ({rubles_in_words(total)}).<br/>"
         if paid else
         f"К оплате: <b>{total:.2f} BYN</b> ({rubles_in_words(total)}).<br/>")
        + f"В том числе НДС 20%: <b>{vat_val:.2f} BYN</b>.<br/>"
        + ("<b>Предоплата 100%</b> — заказ оплачен полностью."
           if paid else
           "<b>Предоплата 100%</b> — оплата ещё не поступила."),
        styles["body"]
    ))
    story.append(Spacer(1, 6))
    story.append(Paragraph(
        ("Чек сформирован автоматически и подтверждает получение предоплаты по заказу. "
         if paid else
         "Чек сформирован автоматически и содержит сумму предоплаты к оплате. "
         "После поступления средств статус обновится, документ можно скачать повторно. ")
        + "Счёт и акт для физического лица не выставляются. Возврат предоплаты при отказе до подачи "
        "техники производится в полном объёме.",
        styles["body"]
    ))
    story.append(Spacer(1, 18))

    sign = Table([[
        Paragraph(f"Получатель: {COMPANY_NAME}<br/><br/>Кассир ____________ / {COMPANY_DIRECTOR} /", styles["table_text"]),
        Paragraph(f"Плательщик: {client_name}<br/><br/>Подпись ____________", styles["table_text"]),
    ]], colWidths=["55%", "45%"])
    sign.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#B0BEC5")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    story.append(sign)

    doc.build(story)
    return output_path


def generate_handover_act_pdf(order: Order, item: OrderItem, output_path: str) -> str:
    """
    Генерация Акта приёма-передачи спецтехники на объекте (PDF).
    Фиксирует метрологические показатели (моточасы, топливо, дефекты, комплектность).
    """
    init_fonts()
    styles = get_styles()

    doc = SimpleDocTemplate(
        output_path,
        pagesize=A4,
        leftMargin=25 * 2.834,
        rightMargin=10 * 2.834,
        topMargin=15 * 2.834,
        bottomMargin=15 * 2.834
    )
    story = []

    act_num = xml_escape(f"АПП-{order.order_number}-{item.id}")
    act_date = item.start_date.strftime("%d.%m.%Y")
    order_year = item.start_date.year if item.start_date else (order.created_at.year if order.created_at else date.today().year)
    equip_name = xml_escape(item.equipment.name if item.equipment else f"Спецтехника #{item.equipment_id}")
    client_name = xml_escape(order.client_legal_name or (order.user.full_name_or_company if order.user else "Заказчик"))
    site_address = xml_escape(order.site_address or "г. Минск")
    contract_ref = xml_escape(order.contract_number or order.order_number)
    foreman_name = xml_escape(order.site_foreman_name or order.contact_name or "уполномоченный представитель")
    foreman_basis = xml_escape(order.site_foreman_basis or "по Спецификации к договору")

    story.append(Paragraph(f"АКТ ПРИЁМА-ПЕРЕДАЧИ СПЕЦТЕХНИКИ НА ОБЪЕКТЕ № {act_num}", styles["title"]))
    story.append(Paragraph(f"к Договору аренды № {contract_ref}", styles["subtitle"]))

    # Место и дата
    h_data = [[Paragraph(f"г. Минск, объект: {site_address}", styles["bold"]), Paragraph(f"«{act_date[:2]}» {act_date[3:5]} {order_year} г.", styles["table_header"])]]
    t_h = Table(h_data, colWidths=["70%", "30%"])
    story.append(t_h)
    story.append(Spacer(1, 8))

    txt_preamble = (
        f"Настоящий Акт составлен представителем Арендодателя ({COMPANY_NAME}) и уполномоченным "
        f"представителем Арендатора ({client_name}) — <b>{foreman_name}</b> "
        f"({foreman_basis}), о том, что Арендодатель передал, "
        f"а Арендатор принял во временное пользование следующую единицу строительной техники:"
    )
    story.append(Paragraph(txt_preamble, styles["body"]))
    story.append(Spacer(1, 6))

    # Сведения о машине
    deliv_val = getattr(item.delivery_type_snapshot, "value", item.delivery_type_snapshot)
    deliv_type_str = "Низкорамный трал (ТТН-1)" if deliv_val == "LOWBOY_TRAILER" else "Своим ходом"
    op_str = "Без оператора (машинист заказчика)" if item.without_operator else "С экипажем компании"
    specs = item.equipment.specifications if item.equipment and item.equipment.specifications else {}

    machine_table_data = [
        [Paragraph("Параметр машины", styles["table_header"]), Paragraph("Значение / Показатель", styles["table_header"])],
        [Paragraph("Модель спецтехники:", styles["bold"]), Paragraph(equip_name, styles["table_text"])],
        [Paragraph("Категория техники:", styles["table_text"]), Paragraph(xml_escape(item.equipment.category.name if item.equipment and item.equipment.category else "Спецтехника"), styles["table_text"])],
        [Paragraph("Режим предоставления:", styles["table_text"]), Paragraph(op_str, styles["table_text"])],
        [Paragraph("Способ доставки:", styles["table_text"]), Paragraph(deliv_type_str, styles["table_text"])],
        [Paragraph("Требуемый срок аренды:", styles["table_text"]), Paragraph(f"{rental_period_text(item)} ({rental_quantity(item)[1]} {rental_quantity(item)[0]})", styles["table_text"])],
    ]
    t_m = Table(machine_table_data, colWidths=["40%", "60%"])
    t_m.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#B0BEC5")),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F0F4F8")),
    ]))
    story.append(t_m)
    story.append(Spacer(1, 8))

    # Метрологический инструментальный контроль
    story.append(Paragraph("РЕЗУЛЬТАТЫ ИНСТРУМЕНТАЛЬНОГО ОСМОТРА ПРИ ПЕРЕДАЧЕ:", styles["bold"]))
    start_hm = f"{item.start_hour_meter:.1f} м/ч" if item.start_hour_meter is not None else "__________ м/ч (заполняется на объекте)"
    start_fuel = f"{item.start_fuel_liters:.1f} л" if item.start_fuel_liters is not None else "__________ литров"
    defects = xml_escape(item.defects_notes or "Видимых дефектов кузова, стрелы и течей гидравлических жидкостей не обнаружено. Техника полностью исправна.")

    control_data = [
        [Paragraph("Контролируемый узел", styles["table_header"]), Paragraph("Фактическое состояние на момент передачи", styles["table_header"])],
        [Paragraph("Показания счетчика моточасов:", styles["bold"]), Paragraph(start_hm, styles["table_text"])],
        [Paragraph("Уровень топлива в баке:", styles["bold"]), Paragraph(start_fuel, styles["table_text"])],
        [Paragraph("Состояние гидросистемы и РВД:", styles["table_text"]), Paragraph("Сухо, подтёков нет, давление в норме", styles["table_text"])],
        [Paragraph("Рабочие органы (ковш/стрела):", styles["table_text"]), Paragraph("Зубья/пальцы на месте, трещин металлоконструкций нет", styles["table_text"])],
        [Paragraph("Комплект ЗИП и безопасность:", styles["table_text"]), Paragraph("Огнетушитель ОП-4, аптечка, маяк, талон ТО в наличии", styles["table_text"])],
        [Paragraph("Особые отметки и дефекты:", styles["bold"]), Paragraph(defects, styles["table_text"])],
    ]
    t_c = Table(control_data, colWidths=["40%", "60%"])
    t_c.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#B0BEC5")),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F0F4F8")),
    ]))
    story.append(t_c)
    story.append(Spacer(1, 10))

    story.append(Paragraph(
        "Техника передана в технически исправном состоянии, пригодном для безопасной эксплуатации. "
        "Претензий к внешнему виду и работоспособности узлов Арендатор не имеет.",
        styles["body"]
    ))
    story.append(Spacer(1, 10))

    # Подписи сторон
    t_sign_data = [
        [
            Paragraph("<b>ПЕРЕДАЛ (Арендодатель):</b><br/><br/>Машинист/водитель: ____________<br/>Дата передачи: " + act_date, styles["table_text"]),
            Paragraph("<b>ПРИНЯЛ (Арендатор):</b><br/><br/>Прораб/ответственный: ___________<br/>ФИО: " + xml_escape(order.site_foreman_name or order.contact_name), styles["table_text"])
        ]
    ]
    t_s = Table(t_sign_data, colWidths=["50%", "50%"])
    t_s.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#B0BEC5"))]))
    story.append(t_s)

    doc.build(story)
    return output_path


def generate_invoice_pdf(order: Order, invoice: Invoice, output_path: str) -> str:
    """
    Генерация официального Счёта-фактуры на оплату аренды (PDF).
    Реквизиты: ЗАО «Альфа-Банк», УНП, НДС 20%, сумма прописью.
    """
    init_fonts()
    styles = get_styles()

    doc = SimpleDocTemplate(
        output_path,
        pagesize=A4,
        leftMargin=20 * 2.834,
        rightMargin=10 * 2.834,
        topMargin=15 * 2.834,
        bottomMargin=15 * 2.834
    )
    story = []

    inv_date = invoice.created_at.strftime("%d.%m.%Y") if invoice.created_at else date.today().strftime("%d.%m.%Y")
    client_name = xml_escape(order.client_legal_name or (order.user.full_name_or_company if order.user else "Заказчик"))
    client_unp = xml_escape(order.client_unp or (order.user.unp if order.user and order.user.unp else "—"))
    inv_num = xml_escape(invoice.invoice_number)
    site_address = xml_escape(order.site_address or "г. Минск")
    order_num = xml_escape(order.order_number)
    contract_ref = xml_escape(order.contract_number or order.order_number)

    story.append(Paragraph(f"СЧЁТ-ФАКТУРА № {inv_num} от {inv_date} г.", styles["title"]))
    story.append(Spacer(1, 6))

    # Банковские реквизиты получателя (Альфа-Банк)
    bank_info_data = [
        [
            Paragraph("<b>Получатель платежа:</b>", styles["table_header"]),
            Paragraph(f"<b>{COMPANY_FULL_NAME}</b>, УНП: <b>{COMPANY_UNP}</b>", styles["table_text"]),
        ],
        [
            Paragraph("<b>Банк получателя:</b>", styles["table_header"]),
            Paragraph(f"<b>{COMPANY_BANK_NAME}</b>, БИК: <b>{COMPANY_BANK_BIK}</b>", styles["table_text"]),
        ],
        [
            Paragraph("<b>Расчетный счет (IBAN):</b>", styles["table_header"]),
            Paragraph(f"<b>{COMPANY_IBAN}</b> (Белорусский рубль, BYN)", styles["table_text"]),
        ],
        [
            Paragraph("<b>Плательщик (Заказчик):</b>", styles["table_header"]),
            Paragraph(f"<b>{client_name}</b>, УНП: {client_unp}, адрес: {site_address}", styles["table_text"]),
        ],
        [
            Paragraph("<b>Основание:</b>", styles["table_header"]),
            Paragraph(f"Заказ #{order_num} (Договор № {contract_ref})", styles["table_text"]),
        ]
    ]
    t_bank = Table(bank_info_data, colWidths=[150, 360])
    t_bank.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#B0BEC5")),
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F0F4F8")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    story.append(t_bank)
    story.append(Spacer(1, 10))

    # Таблица оказания услуг
    table_data = [
        [
            Paragraph("№", styles["table_header"]),
            Paragraph("Наименование услуги", styles["table_header"]),
            Paragraph("Ед.", styles["table_header"]),
            Paragraph("Кол.", styles["table_header"]),
            Paragraph("Цена без НДС", styles["table_header"]),
            Paragraph("Сумма без НДС", styles["table_header"]),
            Paragraph("НДС (20%)", styles["table_header"]),
            Paragraph("Всего с НДС", styles["table_header"]),
        ]
    ]

    row_idx = 1
    for it in order.items:
        equip_name = xml_escape(it.equipment.name if it.equipment else f"Спецтехника #{it.equipment_id}")
        unit, quantity = rental_quantity(it)
        if it.rental_mode == RentalMode.HOURLY:
            work_total = float(it.hours_cost)
        else:
            work_total = float(it.shifts_count * it.price_per_shift_snapshot)
        work_vat = round(work_total * 20 / 120, 2)
        work_no_vat = round(work_total - work_vat, 2)
        unit_price_no_vat = (work_no_vat / quantity) if quantity else 0.0

        table_data.append([
            Paragraph(str(row_idx), styles["small"]),
            Paragraph(f"Аренда: {equip_name} ({rental_period_text(it, short=True)})", styles["table_text"]),
            Paragraph(unit, styles["small"]),
            Paragraph(str(quantity), styles["small"]),
            Paragraph(f"{unit_price_no_vat:.2f}", styles["small"]),
            Paragraph(f"{work_no_vat:.2f}", styles["small"]),
            Paragraph(f"{work_vat:.2f}", styles["small"]),
            Paragraph(f"{work_total:.2f}", styles["small"]),
        ])
        row_idx += 1

        if it.delivery_price_snapshot > 0:
            deliv_val = getattr(it.delivery_type_snapshot, "value", it.delivery_type_snapshot)
            deliv_type_str = "трал" if deliv_val == "LOWBOY_TRAILER" else "своим ходом"
            deliv_total = it.delivery_price_snapshot
            deliv_vat = round(deliv_total * 20 / 120, 2)
            deliv_no_vat = round(deliv_total - deliv_vat, 2)
            table_data.append([
                Paragraph(str(row_idx), styles["small"]),
                Paragraph(f"Доставка на объект ({deliv_type_str}): {equip_name}", styles["table_text"]),
                Paragraph("рейс", styles["small"]),
                Paragraph("1", styles["small"]),
                Paragraph(f"{deliv_no_vat:.2f}", styles["small"]),
                Paragraph(f"{deliv_no_vat:.2f}", styles["small"]),
                Paragraph(f"{deliv_vat:.2f}", styles["small"]),
                Paragraph(f"{deliv_total:.2f}", styles["small"]),
            ])
            row_idx += 1

    # Итоговые строки
    table_data.append([
        Paragraph("", styles["small"]),
        Paragraph("<b>ИТОГО:</b>", styles["table_header"]),
        Paragraph("", styles["small"]),
        Paragraph("", styles["small"]),
        Paragraph("", styles["small"]),
        Paragraph(f"<b>{invoice.amount_without_vat:.2f}</b>", styles["small"]),
        Paragraph(f"<b>{invoice.vat_amount:.2f}</b>", styles["small"]),
        Paragraph(f"<b>{invoice.amount:.2f}</b>", styles["small"]),
    ])

    t_inv = Table(table_data, colWidths=[20, 200, 35, 30, 55, 60, 55, 55])
    t_inv.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#B0BEC5")),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F0F4F8")),
        ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#E2E8F0")),
        ("ALIGN", (3, 1), (3, -1), "CENTER"),
        ("ALIGN", (4, 1), (-1, -1), "RIGHT"),
    ]))
    story.append(t_inv)
    story.append(Spacer(1, 10))

    # Всего к оплате прописью
    story.append(Paragraph(
        f"Всего наименований {row_idx - 1}, на сумму: <b>{invoice.amount:.2f} BYN</b><br/>"
        f"Сумма прописью: <b>{rubles_in_words(invoice.amount)}</b> (в т.ч. НДС 20% — {rubles_in_words(invoice.vat_amount)})",
        styles["body"]
    ))
    story.append(Spacer(1, 6))

    story.append(Paragraph(
        "<b>Назначение платежа:</b> Оплата за аренду спецтехники по счёту № " + invoice.invoice_number + " в т.ч. НДС 20%",
        styles["bold"]
    ))
    story.append(Spacer(1, 15))

    # Подписи
    t_sig = Table([
        [
            Paragraph("Руководитель: ____________ / " + COMPANY_DIRECTOR + " /", styles["table_text"]),
            Paragraph("Главный бухгалтер: ____________ / Петрова Е.В. /", styles["table_text"])
        ]
    ], colWidths=["50%", "50%"])
    story.append(t_sig)

    doc.build(story)
    return output_path
