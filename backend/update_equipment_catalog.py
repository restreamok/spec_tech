"""
Скрипт обновления каталога техники СпецТехАренда.
Реальные машины белорусского рынка с актуальными характеристиками и фото.
Запускать из директории backend/ с активированным venv.
"""
import asyncio
from decimal import Decimal
from sqlalchemy import select
from app.db.session import AsyncSessionLocal
from app.models.equipment import Equipment, EquipmentStatus, DeliveryType

UPDATES = {
    # ── Экскаваторы (cat=1) ────────────────────────────────
    1: dict(
        name="Гусеничный экскаватор Hyundai R220LC-9S",
        description=(
            "Надёжный гусеничный экскаватор 22-тонного класса Hyundai R220LC-9S — "
            "один из самых популярных на белорусском строительном рынке. "
            "Двигатель Cummins QSB6.7 (143 кВт / 194 л.с.), система Auto Idle/Auto Power Off, "
            "современная гидравлика с 3 рабочими режимами. "
            "Идеален для разработки котлованов, траншей и планировочных работ на грунтах I–IV категории."
        ),
        main_image_url="/static/uploads/equipment/hyundai_r220lc.jpg",
        images=["/static/uploads/equipment/hyundai_r220lc.jpg"],
        price_per_shift=Decimal("780.00"),
        price_per_hour=Decimal("115.00"),
        delivery_type=DeliveryType.LOWBOY_TRAILER,
        delivery_price=Decimal("280.00"),
        specifications={
            "operating_weight_kg": 22200,
            "bucket_capacity_m3": 1.07,
            "max_digging_depth_m": 6.76,
            "engine_power_kw": 143,
        },
    ),
    2: dict(
        name="Гусеничный экскаватор JCB JS220 XD",
        description=(
            "JCB JS220 XD — усиленная версия классического 22-тонного экскаватора с "
            "удлинённой стрелой Xtend Dipper. Двигатель JCB Dieselmax (129 кВт), "
            "автоматическая смазка, стандартный ковш 1,1 м³. "
            "Широко применяется на строительстве дорог и жилых кварталов в Беларуси. "
            "Подтверждённый ресурс ходовой части — свыше 10 000 моточасов."
        ),
        main_image_url="/static/uploads/equipment/jcb_js220.jpg",
        images=["/static/uploads/equipment/jcb_js220.jpg"],
        price_per_shift=Decimal("750.00"),
        price_per_hour=Decimal("110.00"),
        delivery_type=DeliveryType.LOWBOY_TRAILER,
        delivery_price=Decimal("280.00"),
        specifications={
            "operating_weight_kg": 21900,
            "bucket_capacity_m3": 1.1,
            "max_digging_depth_m": 6.98,
            "engine_power_kw": 129,
        },
    ),
    3: dict(
        name="Гусеничный экскаватор Komatsu PC210LC-11",
        description=(
            "Komatsu PC210LC-11 — флагман среднего класса с системой мониторинга KOMTRAX "
            "и интеллектуальной гидравликой. Двигатель Komatsu SAA6D107E-3 (119 кВт), "
            "стандарт выбросов Tier 4 Final. Малый расход топлива (≈15 л/ч) и высокая "
            "производительность делают его выгодным для долгосрочных объектов."
        ),
        main_image_url="/static/uploads/equipment/komatsu_pc210lc.jpg",
        images=["/static/uploads/equipment/komatsu_pc210lc.jpg"],
        price_per_shift=Decimal("790.00"),
        price_per_hour=Decimal("118.00"),
        delivery_type=DeliveryType.LOWBOY_TRAILER,
        delivery_price=Decimal("280.00"),
        specifications={
            "operating_weight_kg": 21300,
            "bucket_capacity_m3": 1.04,
            "max_digging_depth_m": 6.64,
            "engine_power_kw": 119,
        },
    ),
    # ── Автокраны (cat=2) ──────────────────────────────────
    4: dict(
        name="Автокран Liebherr LTM 1070-4.2 (70 тонн)",
        description=(
            "Liebherr LTM 1070-4.2 — компактный 4-осный мобильный кран г/п 70 тонн. "
            "Телескопическая стрела 50 м + гусёк до 65 м. Привод 8×8×8, "
            "LICCON-компьютер с защитой от опрокидывания. "
            "Незаменим при строительстве многоэтажных зданий, монтаже инженерных "
            "и башенных металлоконструкций в Минске и областных центрах."
        ),
        main_image_url="/static/uploads/equipment/liebherr_ltm1070.jpg",
        images=["/static/uploads/equipment/liebherr_ltm1070.jpg"],
        price_per_shift=Decimal("1400.00"),
        price_per_hour=Decimal("210.00"),
        delivery_type=DeliveryType.SELF_PROPELLED,
        delivery_price=Decimal("180.00"),
        specifications={
            "lifting_capacity_tons": 70,
            "boom_length_m": 50.0,
            "max_height_m": 65.0,
            "chassis": "Liebherr 4-осное спецшасси",
            "axle_formula": "8×8×8",
        },
    ),
    5: dict(
        name="Автокран Liebherr LTM 1050-3.1 (50 тонн)",
        description=(
            "Liebherr LTM 1050-3.1 — 3-осный автокран г/п 50 тонн с телескопической "
            "стрелой 38 м и гуськом до 54 м. Всеколёсный привод 6×6×6. "
            "Система безопасности LICCON, мониторинг нагрузки в реальном времени. "
            "Один из наиболее востребованных кранов в арендном парке Беларуси."
        ),
        main_image_url="/static/uploads/equipment/liebherr_ltm1050.jpg",
        images=["/static/uploads/equipment/liebherr_ltm1050.jpg"],
        price_per_shift=Decimal("1100.00"),
        price_per_hour=Decimal("165.00"),
        delivery_type=DeliveryType.SELF_PROPELLED,
        delivery_price=Decimal("150.00"),
        specifications={
            "lifting_capacity_tons": 50,
            "boom_length_m": 38.0,
            "max_height_m": 54.0,
            "chassis": "Liebherr 3-осное спецшасси",
            "axle_formula": "6×6×6",
        },
    ),
    6: dict(
        name="Автокран XCMG QY50KA (50 тонн)",
        description=(
            "XCMG QY50KA — мощный 4-осный автокран г/п 50 тонн с колёсной формулой 8×4. "
            "Пятисекционная стрела U-образного профиля 42,7 м, максимальная высота подъёма с гуськом 57,2 м. "
            "Доступная стоимость аренды при высокой надёжности. "
            "Широко используется на промышленном и гражданском строительстве в РБ."
        ),
        main_image_url="/static/uploads/equipment/xcmg_qy50k.jpg",
        images=["/static/uploads/equipment/xcmg_qy50k.jpg"],
        price_per_shift=Decimal("820.00"),
        price_per_hour=Decimal("125.00"),
        delivery_type=DeliveryType.SELF_PROPELLED,
        delivery_price=Decimal("130.00"),
        specifications={
            "lifting_capacity_tons": 50,
            "boom_length_m": 42.7,
            "max_height_m": 57.2,
            "chassis": "XCMG QY50KA",
            "axle_formula": "8×4",
        },
    ),
    # ── Погрузчики (cat=3) ─────────────────────────────────
    7: dict(
        name="Фронтальный погрузчик SDLG L956FH (5 тонн)",
        description=(
            "SDLG L956FH — 5-тонный фронтальный погрузчик с ковшом 3 м³, популярный "
            "на белорусских складах, карьерах и стройплощадках. "
            "Двигатель Weichai WP10G220E343 (162 кВт), шарнирная рама, комфортная ROPS-кабина. "
            "Расход топлива ≈13 л/ч на смешанных работах."
        ),
        main_image_url="/static/uploads/equipment/sdlg_l956f.jpg",
        images=["/static/uploads/equipment/sdlg_l956f.jpg"],
        price_per_shift=Decimal("520.00"),
        price_per_hour=Decimal("78.00"),
        delivery_type=DeliveryType.SELF_PROPELLED,
        delivery_price=Decimal("100.00"),
        specifications={
            "payload_tons": 5.0,
            "bucket_capacity_m3": 3.0,
            "dump_height_m": 3.18,
            "engine_power_kw": 162,
            "operating_weight_kg": 17250,
        },
    ),
    8: dict(
        name="Фронтальный погрузчик Амкодор 332С (Беларусь, 3,4 т)",
        description=(
            "Амкодор 332С — белорусский фронтальный погрузчик г/п 3 400 кг "
            "производства ОАО «Амкодор» (Минск). Двигатель ММЗ Д-260.1 (95 кВт). "
            "Высокая степень локализации: все ключевые узлы производятся в Беларуси. "
            "Оптимален для работы в стеснённых условиях, погрузки сыпучих и снегоуборки."
        ),
        main_image_url="/static/uploads/equipment/amkodor_332.jpg",
        images=["/static/uploads/equipment/amkodor_332.jpg"],
        price_per_shift=Decimal("420.00"),
        price_per_hour=Decimal("63.00"),
        delivery_type=DeliveryType.SELF_PROPELLED,
        delivery_price=Decimal("90.00"),
        specifications={
            "payload_tons": 3.4,
            "bucket_capacity_m3": 1.9,
            "dump_height_m": 2.8,
            "engine_power_kw": 95,
            "operating_weight_kg": 10600,
        },
    ),
    16: dict(
        name="Фронтальный погрузчик Volvo L90H (5,4 т)",
        description=(
            "Volvo L90H — шведский фронтальный погрузчик нового поколения г/п 5 400 кг. "
            "Двигатель Volvo D6J (137 кВт), система OptiShift с блокировкой гидротрансформатора, "
            "полная масса 17 100 кг. Эргономичная кабина Care Cab с обогреваемым стеклом, "
            "дистанционная диагностика CareTrack. Признанный стандарт качества в Европе."
        ),
        main_image_url="/static/uploads/equipment/volvo_l90h.jpg",
        images=["/static/uploads/equipment/volvo_l90h.jpg"],
        price_per_shift=Decimal("560.00"),
        price_per_hour=Decimal("84.00"),
        delivery_type=DeliveryType.SELF_PROPELLED,
        delivery_price=Decimal("110.00"),
        specifications={
            "payload_tons": 5.4,
            "bucket_capacity_m3": 3.3,
            "dump_height_m": 3.21,
            "engine_power_kw": 137,
            "operating_weight_kg": 17100,
        },
    ),
    # ── Автовышки (cat=4) ──────────────────────────────────
    9: dict(
        name="Автовышка телескопическая JLG 660SJ (22 м)",
        description=(
            "JLG 660SJ — самоходный телескопический подъёмник с рабочей высотой 22,0 м "
            "и боковым вылетом 17,4 м. Корзина г/п 340 кг (2 человека + инструмент). "
            "Полный привод 4WD, дизельный двигатель Deutz. "
            "Компенсатор горизонтального положения корзины. "
            "Идеален для монтажных, кровельных и фасадных работ на высоте."
        ),
        main_image_url="/static/uploads/equipment/jlg_660sj.jpg",
        images=["/static/uploads/equipment/jlg_660sj.jpg"],
        price_per_shift=Decimal("520.00"),
        price_per_hour=Decimal("78.00"),
        delivery_type=DeliveryType.LOWBOY_TRAILER,
        delivery_price=Decimal("160.00"),
        specifications={
            "max_working_height_m": 22.0,
            "basket_capacity_kg": 340,
            "lateral_reach_m": 17.4,
            "insulation_volts": 0,
        },
    ),
    10: dict(
        name="Автовышка коленчатая Manitou 160ATJ (16 м)",
        description=(
            "Manitou 160ATJ — самоходная коленчатая подъёмная платформа "
            "рабочей высотой 16,0 м и боковым вылетом 8,3 м. "
            "Поворот корзины ±90°, привод 4WD. "
            "Двигатель Kubota, компактные габариты — "
            "работает на плотных городских площадках и при фасадных работах. Сертификат EN 280."
        ),
        main_image_url="/static/uploads/equipment/manitou_160atj.jpg",
        images=["/static/uploads/equipment/manitou_160atj.jpg"],
        price_per_shift=Decimal("480.00"),
        price_per_hour=Decimal("72.00"),
        delivery_type=DeliveryType.LOWBOY_TRAILER,
        delivery_price=Decimal("150.00"),
        specifications={
            "max_working_height_m": 16.0,
            "basket_capacity_kg": 230,
            "lateral_reach_m": 8.3,
            "insulation_volts": 0,
        },
    ),
    # ── Манипуляторы (cat=5) ───────────────────────────────
    11: dict(
        name="Кран-манипулятор МАЗ-6312 с КМУ Fassi F150A.2 (7,4 т)",
        description=(
            "МАЗ-6312В3 с итальянской КМУ Fassi F150A.2 — один из наиболее распространённых "
            "кранов-манипуляторов в Беларуси. Г/п КМУ 7,4 тонны, вылет 14,5 м, "
            "шасси МАЗ-6312 (6×4, г/п борта 15 тонн), длина платформы 6,2 м. "
            "Быстрая подача кирпича, газосиликатных блоков и стройматериалов на объекты."
        ),
        main_image_url="/static/uploads/equipment/maz_fassi.jpg",
        images=["/static/uploads/equipment/maz_fassi.jpg"],
        price_per_shift=Decimal("680.00"),
        price_per_hour=Decimal("102.00"),
        delivery_type=DeliveryType.SELF_PROPELLED,
        delivery_price=Decimal("80.00"),
        specifications={
            "truck_capacity_tons": 15.0,
            "crane_capacity_tons": 7.4,
            "crane_max_reach_m": 14.5,
            "cargo_bed_length_m": 6.2,
        },
    ),
    12: dict(
        name="Кран-манипулятор КамАЗ-43118 с КМУ Palfinger PK15500 (6,2 т)",
        description=(
            "Вездеходный КамАЗ-43118 (6×6) с австрийской КМУ Palfinger PK15500 Performance — "
            "г/п на крюке 6,2 тонны, вылет 14,6 м. Система управления с защитой от перегрузки, "
            "гидравлические аутригеры. Оптимален для доставки и монтажа ЖБИ, труб, бытовок "
            "и металлоконструкций на объектах со сложным подъездом."
        ),
        main_image_url="/static/uploads/equipment/palfinger_pk16002.jpg",
        images=["/static/uploads/equipment/palfinger_pk16002.jpg"],
        price_per_shift=Decimal("720.00"),
        price_per_hour=Decimal("108.00"),
        delivery_type=DeliveryType.SELF_PROPELLED,
        delivery_price=Decimal("90.00"),
        specifications={
            "truck_capacity_tons": 10.0,
            "crane_capacity_tons": 6.2,
            "crane_max_reach_m": 14.6,
            "cargo_bed_length_m": 6.1,
        },
    ),
    17: dict(
        name="Кран-манипулятор Isuzu Forward с КМУ Unic UR-V340 (3 т)",
        description=(
            "Isuzu Forward с японской тросовой КМУ Unic UR-V340 — компактный манипулятор "
            "г/п 3,03 тонны и вылетом 10 м. Шасси Isuzu Forward (борт 5,0 т), длина платформы 5,2 м. "
            "Небольшие габариты позволяют работать в условиях плотной городской застройки "
            "Минска и областных центров."
        ),
        main_image_url="/static/uploads/equipment/isuzu_unic.jpg",
        images=["/static/uploads/equipment/isuzu_unic.jpg"],
        price_per_shift=Decimal("490.00"),
        price_per_hour=Decimal("74.00"),
        delivery_type=DeliveryType.SELF_PROPELLED,
        delivery_price=Decimal("70.00"),
        specifications={
            "truck_capacity_tons": 5.0,
            "crane_capacity_tons": 3.03,
            "crane_max_reach_m": 10.0,
            "cargo_bed_length_m": 5.2,
        },
    ),
}


async def main():
    async with AsyncSessionLocal() as db:
        equip_all = (await db.execute(select(Equipment).order_by(Equipment.id))).scalars().all()
        eq_by_id = {e.id: e for e in equip_all}

        for eq_id, data in UPDATES.items():
            eq = eq_by_id.get(eq_id)
            if eq is None:
                print(f"  SKIP (not found): id={eq_id}")
                continue
            for field, val in data.items():
                setattr(eq, field, val)
            eq.status = EquipmentStatus.AVAILABLE
            print(f"  UPDATE id={eq_id:2d}: {data['name']}")

        await db.commit()
        print("\n✓ Все 14 активных карточек обновлены.")


if __name__ == "__main__":
    asyncio.run(main())
