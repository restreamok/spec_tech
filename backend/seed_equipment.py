import asyncio
import logging
from sqlalchemy import select
from app.db.session import AsyncSessionLocal
from app.models.category import Category
from app.models.equipment import DeliveryType, Equipment, EquipmentStatus

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

INITIAL_CATEGORIES = [
    {
        "name": "Экскаваторы",
        "slug": "excavators",
        "description": "Гусеничные и колесные экскаваторы для котлованов, траншей, демонтажа и карьерных работ.",
        "image_url": "/static/uploads/equipment/cat_excavator.svg"
    },
    {
        "name": "Автокраны",
        "slug": "truck-cranes",
        "description": "Мобильные стреловые краны на автомобильном шасси для монтажных и погрузочно-разгрузочных работ.",
        "image_url": "/static/uploads/equipment/cat_crane.svg"
    },
    {
        "name": "Фронтальные погрузчики",
        "slug": "wheel-loaders",
        "description": "Тяжелая колесная техника для перемещения сыпучих грузов, расчистки стройплощадок и погрузки.",
        "image_url": "/static/uploads/equipment/cat_loader.svg"
    },
    {
        "name": "Автовышки",
        "slug": "aerial-platforms",
        "description": "Автогидроподъемники (коленчатые и телескопические) для высотных монтажных и фасадных работ.",
        "image_url": "/static/uploads/equipment/cat_aerial.svg"
    },
    {
        "name": "Манипуляторы",
        "slug": "manipulators",
        "description": "Грузовики с крано-манипуляторной установкой (КМУ) для совмещения транспортировки и самопогрузки.",
        "image_url": "/static/uploads/equipment/cat_manipulator.svg"
    }
]

INITIAL_EQUIPMENT = [
    {
        "category_slug": 'excavators',
        "name": 'Гусеничный экскаватор Hyundai R220LC-9S',
        "description": 'Надёжный гусеничный экскаватор 22-тонного класса Hyundai R220LC-9S — один из самых популярных на белорусском строительном рынке. Двигатель Cummins QSB6.7 (143 кВт / 194 л.с.), система Auto Idle/Auto Power Off, современная гидравлика с 3 рабочими режимами. Идеален для разработки котлованов, траншей и планировочных работ на грунтах I–IV категории.',
        "price_per_shift": 780.0,
        "price_per_hour": 115.0,
        "delivery_type": DeliveryType.LOWBOY_TRAILER,
        "delivery_price": 280.0,
        "has_operator": True,
        "allow_without_operator": True,
        "operator_required_doc": 'Удостоверение машиниста экскаватора 6-го разряда',
        "specifications": {'operating_weight_kg': 22200, 'bucket_capacity_m3': 1.07, 'max_digging_depth_m': 6.76, 'engine_power_kw': 143},
        "status": EquipmentStatus.AVAILABLE,
        "main_image_url": '/static/uploads/equipment/hyundai_r220lc.jpg',
        "images": ['/static/uploads/equipment/hyundai_r220lc.jpg'],
    },
    {
        "category_slug": 'excavators',
        "name": 'Гусеничный экскаватор JCB JS220 XD',
        "description": 'JCB JS220 XD — усиленная версия классического 22-тонного экскаватора с удлинённой стрелой Xtend Dipper. Двигатель JCB Dieselmax (129 кВт), автоматическая смазка, стандартный ковш 1,1 м³. Широко применяется на строительстве дорог и жилых кварталов в Беларуси. Подтверждённый ресурс ходовой части — свыше 10 000 моточасов.',
        "price_per_shift": 750.0,
        "price_per_hour": 110.0,
        "delivery_type": DeliveryType.LOWBOY_TRAILER,
        "delivery_price": 280.0,
        "has_operator": True,
        "allow_without_operator": False,
        "operator_required_doc": None,
        "specifications": {'operating_weight_kg': 21900, 'bucket_capacity_m3': 1.1, 'max_digging_depth_m': 6.98, 'engine_power_kw': 129},
        "status": EquipmentStatus.AVAILABLE,
        "main_image_url": '/static/uploads/equipment/jcb_js220.jpg',
        "images": ['/static/uploads/equipment/jcb_js220.jpg'],
    },
    {
        "category_slug": 'excavators',
        "name": 'Гусеничный экскаватор Komatsu PC210LC-11',
        "description": 'Komatsu PC210LC-11 — флагман среднего класса с системой мониторинга KOMTRAX и интеллектуальной гидравликой. Двигатель Komatsu SAA6D107E-3 (119 кВт), стандарт выбросов Tier 4 Final. Малый расход топлива (≈15 л/ч) и высокая производительность делают его выгодным для долгосрочных объектов.',
        "price_per_shift": 790.0,
        "price_per_hour": 118.0,
        "delivery_type": DeliveryType.LOWBOY_TRAILER,
        "delivery_price": 280.0,
        "has_operator": True,
        "allow_without_operator": True,
        "operator_required_doc": 'Удостоверение тракториста-машиниста категории E',
        "specifications": {'operating_weight_kg': 21300, 'bucket_capacity_m3': 1.04, 'max_digging_depth_m': 6.64, 'engine_power_kw': 119},
        "status": EquipmentStatus.AVAILABLE,
        "main_image_url": '/static/uploads/equipment/komatsu_pc210lc.jpg',
        "images": ['/static/uploads/equipment/komatsu_pc210lc.jpg'],
    },
    {
        "category_slug": 'truck-cranes',
        "name": 'Автокран Liebherr LTM 1070-4.2 (70 тонн)',
        "description": 'Liebherr LTM 1070-4.2 — компактный 4-осный мобильный кран г/п 70 тонн. Телескопическая стрела 50 м + гусёк до 65 м. Привод 8×8×8, LICCON-компьютер с защитой от опрокидывания. Незаменим при строительстве многоэтажных зданий, монтаже инженерных и башенных металлоконструкций в Минске и областных центрах.',
        "price_per_shift": 1400.0,
        "price_per_hour": 210.0,
        "delivery_type": DeliveryType.SELF_PROPELLED,
        "delivery_price": 180.0,
        "has_operator": True,
        "allow_without_operator": False,
        "operator_required_doc": None,
        "specifications": {'lifting_capacity_tons': 70, 'boom_length_m': 50.0, 'max_height_m': 65.0, 'chassis': 'Liebherr 4-осное спецшасси', 'axle_formula': '8×8×8'},
        "status": EquipmentStatus.AVAILABLE,
        "main_image_url": '/static/uploads/equipment/liebherr_ltm1070.jpg',
        "images": ['/static/uploads/equipment/liebherr_ltm1070.jpg'],
    },
    {
        "category_slug": 'truck-cranes',
        "name": 'Автокран Liebherr LTM 1050-3.1 (50 тонн)',
        "description": 'Liebherr LTM 1050-3.1 — 3-осный автокран г/п 50 тонн с телескопической стрелой 38 м и гуськом до 54 м. Всеколёсный привод 6×6×6. Система безопасности LICCON, мониторинг нагрузки в реальном времени. Один из наиболее востребованных кранов в арендном парке Беларуси.',
        "price_per_shift": 1100.0,
        "price_per_hour": 165.0,
        "delivery_type": DeliveryType.SELF_PROPELLED,
        "delivery_price": 150.0,
        "has_operator": True,
        "allow_without_operator": False,
        "operator_required_doc": None,
        "specifications": {'lifting_capacity_tons': 50, 'boom_length_m': 38.0, 'max_height_m': 54.0, 'chassis': 'Liebherr 3-осное спецшасси', 'axle_formula': '6×6×6'},
        "status": EquipmentStatus.AVAILABLE,
        "main_image_url": '/static/uploads/equipment/liebherr_ltm1050.jpg',
        "images": ['/static/uploads/equipment/liebherr_ltm1050.jpg'],
    },
    {
        "category_slug": 'truck-cranes',
        "name": 'Автокран XCMG QY50KA (50 тонн)',
        "description": 'XCMG QY50KA — мощный 4-осный автокран г/п 50 тонн с колёсной формулой 8×4. Пятисекционная стрела U-образного профиля 42,7 м, максимальная высота подъёма с гуськом 57,2 м. Доступная стоимость аренды при высокой надёжности. Широко используется на промышленном и гражданском строительстве в РБ.',
        "price_per_shift": 820.0,
        "price_per_hour": 125.0,
        "delivery_type": DeliveryType.SELF_PROPELLED,
        "delivery_price": 130.0,
        "has_operator": True,
        "allow_without_operator": False,
        "operator_required_doc": None,
        "specifications": {'lifting_capacity_tons': 50, 'boom_length_m': 42.7, 'max_height_m': 57.2, 'chassis': 'XCMG QY50KA', 'axle_formula': '8×4'},
        "status": EquipmentStatus.AVAILABLE,
        "main_image_url": '/static/uploads/equipment/xcmg_qy50k.jpg',
        "images": ['/static/uploads/equipment/xcmg_qy50k.jpg'],
    },
    {
        "category_slug": 'wheel-loaders',
        "name": 'Фронтальный погрузчик SDLG L956FH (5 тонн)',
        "description": 'SDLG L956FH — 5-тонный фронтальный погрузчик с ковшом 3 м³, популярный на белорусских складах, карьерах и стройплощадках. Двигатель Weichai WP10G220E343 (162 кВт), шарнирная рама, комфортная ROPS-кабина. Расход топлива ≈13 л/ч на смешанных работах.',
        "price_per_shift": 520.0,
        "price_per_hour": 78.0,
        "delivery_type": DeliveryType.SELF_PROPELLED,
        "delivery_price": 100.0,
        "has_operator": True,
        "allow_without_operator": True,
        "operator_required_doc": 'Удостоверение тракториста-машиниста категории D',
        "specifications": {'payload_tons': 5.0, 'bucket_capacity_m3': 3.0, 'dump_height_m': 3.18, 'engine_power_kw': 162, 'operating_weight_kg': 17250},
        "status": EquipmentStatus.AVAILABLE,
        "main_image_url": '/static/uploads/equipment/sdlg_l956f.jpg',
        "images": ['/static/uploads/equipment/sdlg_l956f.jpg'],
    },
    {
        "category_slug": 'wheel-loaders',
        "name": 'Фронтальный погрузчик Амкодор 332С (Беларусь, 3,4 т)',
        "description": 'Амкодор 332С — белорусский фронтальный погрузчик г/п 3 400 кг производства ОАО «Амкодор» (Минск). Двигатель ММЗ Д-260.1 (95 кВт). Высокая степень локализации: все ключевые узлы производятся в Беларуси. Оптимален для работы в стеснённых условиях, погрузки сыпучих и снегоуборки.',
        "price_per_shift": 420.0,
        "price_per_hour": 63.0,
        "delivery_type": DeliveryType.SELF_PROPELLED,
        "delivery_price": 90.0,
        "has_operator": True,
        "allow_without_operator": True,
        "operator_required_doc": 'Удостоверение тракториста-машиниста категории D',
        "specifications": {'payload_tons': 3.4, 'bucket_capacity_m3': 1.9, 'dump_height_m': 2.8, 'engine_power_kw': 95, 'operating_weight_kg': 10600},
        "status": EquipmentStatus.AVAILABLE,
        "main_image_url": '/static/uploads/equipment/amkodor_332.jpg',
        "images": ['/static/uploads/equipment/amkodor_332.jpg'],
    },
    {
        "category_slug": 'wheel-loaders',
        "name": 'Фронтальный погрузчик Volvo L90H (5,4 т)',
        "description": 'Volvo L90H — шведский фронтальный погрузчик нового поколения г/п 5 400 кг. Двигатель Volvo D6J (137 кВт), система OptiShift с блокировкой гидротрансформатора, полная масса 17 100 кг. Эргономичная кабина Care Cab с обогреваемым стеклом, дистанционная диагностика CareTrack. Признанный стандарт качества в Европе.',
        "price_per_shift": 560.0,
        "price_per_hour": 84.0,
        "delivery_type": DeliveryType.SELF_PROPELLED,
        "delivery_price": 110.0,
        "has_operator": True,
        "allow_without_operator": False,
        "operator_required_doc": None,
        "specifications": {'payload_tons': 5.4, 'bucket_capacity_m3': 3.3, 'dump_height_m': 3.21, 'engine_power_kw': 137, 'operating_weight_kg': 17100},
        "status": EquipmentStatus.AVAILABLE,
        "main_image_url": '/static/uploads/equipment/volvo_l90h.jpg',
        "images": ['/static/uploads/equipment/volvo_l90h.jpg'],
    },
    {
        "category_slug": 'aerial-platforms',
        "name": 'Автовышка телескопическая JLG 660SJ (22 м)',
        "description": 'JLG 660SJ — самоходный телескопический подъёмник с рабочей высотой 22,0 м и боковым вылетом 17,4 м. Корзина г/п 340 кг (2 человека + инструмент). Полный привод 4WD, дизельный двигатель Deutz. Компенсатор горизонтального положения корзины. Идеален для монтажных, кровельных и фасадных работ на высоте.',
        "price_per_shift": 520.0,
        "price_per_hour": 78.0,
        "delivery_type": DeliveryType.LOWBOY_TRAILER,
        "delivery_price": 160.0,
        "has_operator": True,
        "allow_without_operator": False,
        "operator_required_doc": None,
        "specifications": {'max_working_height_m': 22.0, 'basket_capacity_kg': 340, 'lateral_reach_m': 17.4, 'insulation_volts': 0},
        "status": EquipmentStatus.AVAILABLE,
        "main_image_url": '/static/uploads/equipment/jlg_660sj.jpg',
        "images": ['/static/uploads/equipment/jlg_660sj.jpg'],
    },
    {
        "category_slug": 'aerial-platforms',
        "name": 'Автовышка коленчатая Manitou 160ATJ (16 м)',
        "description": 'Manitou 160ATJ — самоходная коленчатая подъёмная платформа рабочей высотой 16,0 м и боковым вылетом 8,3 м. Поворот корзины ±90°, привод 4WD. Двигатель Kubota, компактные габариты — работает на плотных городских площадках и при фасадных работах. Сертификат EN 280.',
        "price_per_shift": 480.0,
        "price_per_hour": 72.0,
        "delivery_type": DeliveryType.LOWBOY_TRAILER,
        "delivery_price": 150.0,
        "has_operator": True,
        "allow_without_operator": False,
        "operator_required_doc": None,
        "specifications": {'max_working_height_m': 16.0, 'basket_capacity_kg': 230, 'lateral_reach_m': 8.3, 'insulation_volts': 0},
        "status": EquipmentStatus.AVAILABLE,
        "main_image_url": '/static/uploads/equipment/manitou_160atj.jpg',
        "images": ['/static/uploads/equipment/manitou_160atj.jpg'],
    },
    {
        "category_slug": 'manipulators',
        "name": 'Кран-манипулятор МАЗ-6312 с КМУ Fassi F150A.2 (7,4 т)',
        "description": 'МАЗ-6312В3 с итальянской КМУ Fassi F150A.2 — один из наиболее распространённых кранов-манипуляторов в Беларуси. Г/п КМУ 7,4 тонны, вылет 14,5 м, шасси МАЗ-6312 (6×4, г/п борта 15 тонн), длина платформы 6,2 м. Быстрая подача кирпича, газосиликатных блоков и стройматериалов на объекты.',
        "price_per_shift": 680.0,
        "price_per_hour": 102.0,
        "delivery_type": DeliveryType.SELF_PROPELLED,
        "delivery_price": 80.0,
        "has_operator": True,
        "allow_without_operator": False,
        "operator_required_doc": None,
        "specifications": {'truck_capacity_tons': 15.0, 'crane_capacity_tons': 7.4, 'crane_max_reach_m': 14.5, 'cargo_bed_length_m': 6.2},
        "status": EquipmentStatus.AVAILABLE,
        "main_image_url": '/static/uploads/equipment/maz_fassi.jpg',
        "images": ['/static/uploads/equipment/maz_fassi.jpg'],
    },
    {
        "category_slug": 'manipulators',
        "name": 'Кран-манипулятор КамАЗ-43118 с КМУ Palfinger PK15500 (6,2 т)',
        "description": 'Вездеходный КамАЗ-43118 (6×6) с австрийской КМУ Palfinger PK15500 Performance — г/п на крюке 6,2 тонны, вылет 14,6 м. Система управления с защитой от перегрузки, гидравлические аутригеры. Оптимален для доставки и монтажа ЖБИ, труб, бытовок и металлоконструкций на объектах со сложным подъездом.',
        "price_per_shift": 720.0,
        "price_per_hour": 108.0,
        "delivery_type": DeliveryType.SELF_PROPELLED,
        "delivery_price": 90.0,
        "has_operator": True,
        "allow_without_operator": False,
        "operator_required_doc": None,
        "specifications": {'truck_capacity_tons': 10.0, 'crane_capacity_tons': 6.2, 'crane_max_reach_m': 14.6, 'cargo_bed_length_m': 6.1},
        "status": EquipmentStatus.AVAILABLE,
        "main_image_url": '/static/uploads/equipment/palfinger_pk16002.jpg',
        "images": ['/static/uploads/equipment/palfinger_pk16002.jpg'],
    },
    {
        "category_slug": 'manipulators',
        "name": 'Кран-манипулятор Isuzu Forward с КМУ Unic UR-V340 (3 т)',
        "description": 'Isuzu Forward с японской тросовой КМУ Unic UR-V340 — компактный манипулятор г/п 3,03 тонны и вылетом 10 м. Шасси Isuzu Forward (борт 5,0 т), длина платформы 5,2 м. Небольшие габариты позволяют работать в условиях плотной городской застройки Минска и областных центров.',
        "price_per_shift": 490.0,
        "price_per_hour": 74.0,
        "delivery_type": DeliveryType.SELF_PROPELLED,
        "delivery_price": 70.0,
        "has_operator": True,
        "allow_without_operator": False,
        "operator_required_doc": None,
        "specifications": {'truck_capacity_tons': 5.0, 'crane_capacity_tons': 3.03, 'crane_max_reach_m': 10.0, 'cargo_bed_length_m': 5.2},
        "status": EquipmentStatus.AVAILABLE,
        "main_image_url": '/static/uploads/equipment/isuzu_unic.jpg',
        "images": ['/static/uploads/equipment/isuzu_unic.jpg'],
    },
]

async def seed_data():
    """Заполнение базы данных начальными категориями и позициями спецтехники."""
    logger.info("Запуск сидинга категорий и техники...")

    async with AsyncSessionLocal() as session:
        # 1. Сидинг категорий
        cat_map = {}
        for cat_data in INITIAL_CATEGORIES:
            stmt = select(Category).where(Category.slug == cat_data["slug"])
            result = await session.execute(stmt)
            category = result.scalar_one_or_none()

            if not category:
                category = Category(
                    name=cat_data["name"],
                    slug=cat_data["slug"],
                    description=cat_data["description"],
                    image_url=cat_data["image_url"]
                )
                session.add(category)
                await session.flush()
                logger.info(f"Создана категория: {category.name} (id={category.id}, slug={category.slug})")
            else:
                logger.info(f"Категория уже существует: {category.name} (id={category.id})")

            cat_map[cat_data["slug"]] = category.id

        await session.commit()

        # 2. Сидинг спецтехники
        for equip_data in INITIAL_EQUIPMENT:
            cat_slug = equip_data["category_slug"]
            cat_id = cat_map.get(cat_slug)
            if not cat_id:
                logger.warning(f"Пропуск техники {equip_data['name']}: категория {cat_slug} не найдена")
                continue

            stmt = select(Equipment).where(Equipment.name == equip_data["name"])
            result = await session.execute(stmt)
            existing = result.scalar_one_or_none()

            if not existing:
                equipment = Equipment(
                    category_id=cat_id,
                    name=equip_data["name"],
                    description=equip_data["description"],
                    price_per_shift=equip_data["price_per_shift"],
                    price_per_hour=equip_data["price_per_hour"],
                    delivery_type=equip_data["delivery_type"],
                    delivery_price=equip_data["delivery_price"],
                    has_operator=equip_data["has_operator"],
                    allow_without_operator=equip_data["allow_without_operator"],
                    operator_required_doc=equip_data["operator_required_doc"],
                    specifications=equip_data["specifications"],
                    status=equip_data["status"],
                    main_image_url=equip_data["main_image_url"],
                    images=equip_data["images"]
                )
                session.add(equipment)
                logger.info(f"Добавлена спецтехника: {equip_data['name']}")
            else:
                logger.info(f"Спецтехника уже существует: {equip_data['name']} (id={existing.id})")

        await session.commit()
        logger.info("Сидинг успешно завершен!")


if __name__ == "__main__":
    asyncio.run(seed_data())
