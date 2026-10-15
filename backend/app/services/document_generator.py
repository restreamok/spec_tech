import os
from datetime import date, datetime
from typing import List, Optional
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

from app.models.invoice import Invoice
from app.models.order import Order, OrderItem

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
    contract_num = order.contract_number or f"АР-{order.order_number}"
    contract_dt = order.contract_date.strftime("%d.%m.%Y") if order.contract_date else date.today().strftime("%d.%m.%Y")
    client_name = order.client_legal_name or (order.user.full_name_or_company if order.user else "Заказчик")

    story.append(Paragraph(f"ДОГОВОР АРЕНДЫ СТРОИТЕЛЬНОЙ И СПЕЦИАЛЬНОЙ ТЕХНИКИ № {contract_num}", styles["title"]))
    
    # Шапка: г. Минск и Дата
    header_data = [
        [Paragraph("г. Минск", styles["bold"]), Paragraph(f"«{contract_dt[:2]}» {contract_dt[3:5]} 2026 г.", styles["table_header"])]
    ]
    t_head = Table(header_data, colWidths=["50%", "50%"])
    t_head.setStyle(TableStyle([("ALIGN", (1, 0), (1, 0), "RIGHT"), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(t_head)
    story.append(Spacer(1, 8))

    # Преамбула
    preamble = (
        f"{COMPANY_FULL_NAME}, именуемое в дальнейшем «Арендодатель», в лице директора {COMPANY_DIRECTOR}, "
        f"действующего на основании Устава, с одной стороны, и {client_name}, именуемое в дальнейшем «Арендатор», "
        f"в лице {order.client_signatory_name or 'уполномоченного представителя'}, действующего на основании "
        f"{order.client_signatory_basis or 'Устава'}, с другой стороны, заключили настоящий Договор о нижеследующем:"
    )
    story.append(Paragraph(preamble, styles["body"]))
    story.append(Spacer(1, 4))

    # Раздел 1. Предмет договора
    story.append(Paragraph("1. ПРЕДМЕТ ДОГОВОРА", styles["bold"]))
    p1 = (
        "1.1. Арендодатель обязуется предоставить Арендатору за плату во временное владение и пользование "
        "строительную и специальную технику (далее — «Техника»), указанную в Спецификации (п. 1.2), для выполнения "
        f"работ на строительном объекте Арендатора по адресу: <b>{order.site_address}</b>."
    )
    story.append(Paragraph(p1, styles["body"]))

    # Спецификация техники (таблица)
    table_data = [
        [
            Paragraph("№", styles["table_header"]),
            Paragraph("Наименование модели техники", styles["table_header"]),
            Paragraph("Период аренды", styles["table_header"]),
            Paragraph("Смен (8ч)", styles["table_header"]),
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
            Paragraph(f"{it.start_date.strftime('%d.%m')} - {it.end_date.strftime('%d.%m.%y')}", styles["small"]),
            Paragraph(str(it.shifts_count), styles["small"]),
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
    p2 = (
        f"2.1. Доставка техники на объект осуществляется к сроку: <b>{order.delivery_datetime.strftime('%d.%m.%Y %H:%M')}</b>. "
        "Передача техники на стройплощадке оформляется двусторонним <b>Актом приёма-передачи спецтехники</b>, подписываемым "
        f"уполномоченным лицом Арендатора на объекте: {order.site_foreman_name or order.contact_name} (тел. {order.site_foreman_phone or order.contact_phone}).<br/>"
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
    
    unp_client = order.client_unp or (order.user.unp if order.user and order.user.unp else "—")
    addr_client = order.client_legal_address or order.site_address
    bank_client = order.client_bank_name or "ОАО «Приорбанк»"
    bik_client = order.client_bank_bik or "PJCBBY2X"
    iban_client = order.client_iban or "BY00 PJCB 0000 0000 0000 0000 0000"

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
                f"Тел.: {order.contact_phone}<br/>"
                f"Банк: <b>{bank_client}</b><br/>"
                f"БИК: <b>{bik_client}</b><br/>"
                f"Р/с (IBAN): <b>{iban_client}</b><br/><br/>"
                f"Руководитель: ___________ / {order.client_signatory_name or order.contact_name} /<br/>"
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

    act_num = f"АПП-{order.order_number}-{item.id}"
    act_date = item.start_date.strftime("%d.%m.%Y")
    equip_name = item.equipment.name if item.equipment else f"Спецтехника #{item.equipment_id}"
    client_name = order.client_legal_name or (order.user.full_name_or_company if order.user else "Заказчик")

    story.append(Paragraph(f"АКТ ПРИЁМА-ПЕРЕДАЧИ СПЕЦТЕХНИКИ НА ОБЪЕКТЕ № {act_num}", styles["title"]))
    story.append(Paragraph(f"к Договору аренды № {order.contract_number or order.order_number}", styles["subtitle"]))

    # Место и дата
    h_data = [[Paragraph(f"г. Минск, объект: {order.site_address}", styles["bold"]), Paragraph(f"«{act_date[:2]}» {act_date[3:5]} 2026 г.", styles["table_header"])]]
    t_h = Table(h_data, colWidths=["70%", "30%"])
    story.append(t_h)
    story.append(Spacer(1, 8))

    txt_preamble = (
        f"Настоящий Акт составлен представителем Арендодателя ({COMPANY_NAME}) и уполномоченным "
        f"представителем Арендатора ({client_name}) — <b>{order.site_foreman_name or order.contact_name}</b> "
        f"({order.site_foreman_basis or 'по Спецификации к договору'}), о том, что Арендодатель передал, "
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
        [Paragraph("Категория техники:", styles["table_text"]), Paragraph(item.equipment.category.name if item.equipment and item.equipment.category else "Спецтехника", styles["table_text"])],
        [Paragraph("Режим предоставления:", styles["table_text"]), Paragraph(op_str, styles["table_text"])],
        [Paragraph("Способ доставки:", styles["table_text"]), Paragraph(deliv_type_str, styles["table_text"])],
        [Paragraph("Требуемый срок аренды:", styles["table_text"]), Paragraph(f"с {item.start_date.strftime('%d.%m.%Y')} по {item.end_date.strftime('%d.%m.%Y')} ({item.shifts_count} смен)", styles["table_text"])],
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
    defects = item.defects_notes or "Видимых дефектов кузова, стрелы и течей гидравлических жидкостей не обнаружено. Техника полностью исправна."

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
            Paragraph("<b>ПРИНЯЛ (Арендатор):</b><br/><br/>Прораб/ответственный: ___________<br/>ФИО: " + (order.site_foreman_name or order.contact_name), styles["table_text"])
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

    inv_date = invoice.created_at.strftime("%d.%m.%Y")
    client_name = order.client_legal_name or (order.user.full_name_or_company if order.user else "Заказчик")
    client_unp = order.client_unp or (order.user.unp if order.user and order.user.unp else "—")

    story.append(Paragraph(f"СЧЁТ-ФАКТУРА № {invoice.invoice_number} от {inv_date} г.", styles["title"]))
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
            Paragraph(f"<b>{client_name}</b>, УНП: {client_unp}, адрес: {order.site_address}", styles["table_text"]),
        ],
        [
            Paragraph("<b>Основание:</b>", styles["table_header"]),
            Paragraph(f"Заказ #{order.order_number} (Договор № {order.contract_number or order.order_number})", styles["table_text"]),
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
        equip_name = it.equipment.name if it.equipment else f"Спецтехника #{it.equipment_id}"
        shifts_total = it.shifts_count * it.price_per_shift_snapshot
        shifts_vat = round(shifts_total * 20 / 120, 2)
        shifts_no_vat = round(shifts_total - shifts_vat, 2)

        table_data.append([
            Paragraph(str(row_idx), styles["small"]),
            Paragraph(f"Аренда: {equip_name} (с {it.start_date.strftime('%d.%m')} по {it.end_date.strftime('%d.%m.%Y')})", styles["table_text"]),
            Paragraph("смена", styles["small"]),
            Paragraph(str(it.shifts_count), styles["small"]),
            Paragraph(f"{(shifts_no_vat / it.shifts_count):.2f}", styles["small"]),
            Paragraph(f"{shifts_no_vat:.2f}", styles["small"]),
            Paragraph(f"{shifts_vat:.2f}", styles["small"]),
            Paragraph(f"{shifts_total:.2f}", styles["small"]),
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
