/* СпецТехАренда — кастомный календарь для полей даты. */
(() => {
    'use strict';

    const MONTHS = [
        'Январь', 'Февраль', 'Март', 'Апрель', 'Май', 'Июнь',
        'Июль', 'Август', 'Сентябрь', 'Октябрь', 'Ноябрь', 'Декабрь'
    ];
    const WEEKDAYS = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс'];
    const controllers = new WeakMap();
    const byId = new Map();
    let sequence = 0;

    let popover = null;
    let active = null;
    let viewYear = 0;
    let viewMonth = 0;

    function pad(value) {
        return String(value).padStart(2, '0');
    }

    function toIso(date) {
        return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
    }

    function parseIso(value) {
        const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(value || ''));
        if (!match) return null;
        const year = Number(match[1]);
        const month = Number(match[2]) - 1;
        const day = Number(match[3]);
        const date = new Date(year, month, day);
        if (
            date.getFullYear() !== year
            || date.getMonth() !== month
            || date.getDate() !== day
        ) {
            return null;
        }
        return date;
    }

    function formatRu(value) {
        const date = parseIso(value);
        if (!date) return '';
        return `${pad(date.getDate())}.${pad(date.getMonth() + 1)}.${date.getFullYear()}`;
    }

    function dateKey(date) {
        return date.getFullYear() * 10000 + (date.getMonth() + 1) * 100 + date.getDate();
    }

    function todayIso() {
        return toIso(new Date());
    }

    function buildPopover() {
        const el = document.createElement('div');
        el.className = 'datepicker-popover';
        el.hidden = true;
        el.setAttribute('role', 'dialog');
        el.setAttribute('aria-label', 'Выбор даты');
        el.innerHTML = `
            <div class="datepicker-head">
                <button type="button" class="datepicker-nav" data-nav="-1" aria-label="Предыдущий месяц">
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 6l-6 6 6 6"></path></svg>
                </button>
                <p class="datepicker-title" data-title>Выбор даты</p>
                <button type="button" class="datepicker-nav" data-nav="1" aria-label="Следующий месяц">
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 6l6 6-6 6"></path></svg>
                </button>
            </div>
            <div class="datepicker-weekdays" aria-hidden="true">
                ${WEEKDAYS.map((day) => `<span>${day}</span>`).join('')}
            </div>
            <div class="datepicker-grid" data-grid></div>
            <div class="datepicker-foot">
                <button type="button" class="datepicker-today" data-today>Сегодня</button>
            </div>
        `;
        document.body.appendChild(el);

        el.querySelectorAll('[data-nav]').forEach((button) => {
            button.addEventListener('click', () => {
                const delta = Number(button.dataset.nav);
                const next = new Date(viewYear, viewMonth + delta, 1);
                viewYear = next.getFullYear();
                viewMonth = next.getMonth();
                render();
            });
        });

        el.querySelector('[data-today]').addEventListener('click', () => {
            if (!active) return;
            const today = new Date();
            const key = dateKey(today);
            if (
                (!active.getMin() || key >= dateKey(parseIso(active.getMin())))
                && (!active.getMax() || key <= dateKey(parseIso(active.getMax())))
            ) {
                selectDate(toIso(today));
                return;
            }
            viewYear = today.getFullYear();
            viewMonth = today.getMonth();
            render();
        });

        return el;
    }

    function ensurePopover() {
        if (!popover) popover = buildPopover();
        return popover;
    }

    function render() {
        if (!popover || !active) return;

        popover.querySelector('[data-title]').textContent = `${MONTHS[viewMonth]} ${viewYear}`;

        const grid = popover.querySelector('[data-grid]');
        const fragment = document.createDocumentFragment();
        const first = new Date(viewYear, viewMonth, 1);
        const mondayOffset = (first.getDay() + 6) % 7;
        const start = new Date(viewYear, viewMonth, 1 - mondayOffset);

        const selectedKey = parseIso(active.getValue()) ? dateKey(parseIso(active.getValue())) : null;
        const todayKey = dateKey(new Date());
        const minDate = parseIso(active.getMin());
        const maxDate = parseIso(active.getMax());
        const minKey = minDate ? dateKey(minDate) : null;
        const maxKey = maxDate ? dateKey(maxDate) : null;

        for (let index = 0; index < 42; index += 1) {
            const date = new Date(start.getFullYear(), start.getMonth(), start.getDate() + index);
            const key = dateKey(date);
            const button = document.createElement('button');
            button.type = 'button';
            button.className = 'datepicker-day';
            button.textContent = String(date.getDate());
            button.dataset.iso = toIso(date);
            button.setAttribute('aria-label', `${date.getDate()} ${MONTHS[date.getMonth()].toLowerCase()} ${date.getFullYear()}`);

            if (date.getMonth() !== viewMonth) button.classList.add('is-outside');
            if (key === todayKey) button.classList.add('is-today');
            if (selectedKey !== null && key === selectedKey) button.classList.add('is-selected');

            const disabled = (minKey !== null && key < minKey) || (maxKey !== null && key > maxKey);
            if (disabled) {
                button.disabled = true;
                button.classList.add('is-disabled');
            }

            button.addEventListener('click', () => selectDate(button.dataset.iso));
            fragment.appendChild(button);
        }

        grid.replaceChildren(fragment);
    }

    function selectDate(iso) {
        if (!active) return;
        const controller = active;
        controller.setValue(iso, { emit: true });
        close();
        controller.button.focus();
    }

    function positionPopover() {
        if (!popover || !active || popover.hidden) return;

        const isSheet = window.matchMedia('(max-width: 560px)').matches;
        popover.classList.toggle('is-sheet', isSheet);
        if (isSheet) {
            popover.style.left = '';
            popover.style.top = '';
            return;
        }

        const rect = active.button.getBoundingClientRect();
        const width = popover.offsetWidth;
        const height = popover.offsetHeight;
        const margin = 12;

        let left = rect.left;
        if (left + width > window.innerWidth - margin) {
            left = window.innerWidth - width - margin;
        }
        left = Math.max(margin, left);

        let top = rect.bottom + 6;
        if (top + height > window.innerHeight - margin) {
            const above = rect.top - height - 6;
            top = above >= margin ? above : Math.max(margin, window.innerHeight - height - margin);
        }

        popover.style.left = `${left}px`;
        popover.style.top = `${top}px`;
    }

    function close() {
        if (!popover || popover.hidden) return;
        popover.hidden = true;
        popover.classList.remove('is-sheet');
        if (active) active.button.setAttribute('aria-expanded', 'false');
        active = null;
        document.removeEventListener('pointerdown', onDocumentPointerDown, true);
        document.removeEventListener('keydown', onDocumentKeydown, true);
        window.removeEventListener('resize', positionPopover);
        window.removeEventListener('scroll', onWindowScroll, true);
    }

    function open(controller) {
        if (active === controller && popover && !popover.hidden) {
            close();
            return;
        }

        close();
        ensurePopover();
        active = controller;

        const selected = parseIso(controller.getValue());
        const base = selected || parseIso(controller.getMin()) || new Date();
        viewYear = base.getFullYear();
        viewMonth = base.getMonth();

        render();
        popover.hidden = false;
        popover.classList.remove('is-sheet');
        controller.button.setAttribute('aria-expanded', 'true');
        positionPopover();

        const focusTarget = popover.querySelector('.datepicker-day.is-selected:not(.is-disabled)')
            || popover.querySelector('.datepicker-day.is-today:not(.is-disabled)')
            || popover.querySelector('.datepicker-day:not(.is-disabled)');
        if (focusTarget) focusTarget.focus({ preventScroll: true });

        document.addEventListener('pointerdown', onDocumentPointerDown, true);
        document.addEventListener('keydown', onDocumentKeydown, true);
        window.addEventListener('resize', positionPopover);
        window.addEventListener('scroll', onWindowScroll, true);
    }

    function onDocumentPointerDown(event) {
        if (!popover || popover.hidden) return;
        if (popover.contains(event.target)) return;
        if (active && active.button === event.target) return;
        close();
    }

    function onDocumentKeydown(event) {
        if (event.key !== 'Escape' || !popover || popover.hidden) return;
        event.preventDefault();
        event.stopPropagation();
        const controller = active;
        close();
        if (controller) controller.button.focus();
    }

    function onWindowScroll(event) {
        if (popover && event.target === popover) return;
        close();
    }

    function attach(input, options = {}) {
        if (!input) return null;
        if (controllers.has(input)) return controllers.get(input);

        const originalId = input.id || '';
        const initialValue = options.value !== undefined ? options.value : input.value;
        let minValue = options.min !== undefined ? options.min : (input.getAttribute('min') || '');
        let maxValue = options.max !== undefined ? options.max : (input.getAttribute('max') || '');
        const required = options.required !== undefined ? options.required : input.required;
        const placeholder = options.placeholder || 'дд.мм.гггг';

        const wrapper = document.createElement('div');
        wrapper.className = 'date-field';

        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'date-field-control';
        button.id = originalId ? `${originalId}__display` : `datepicker-display-${sequence += 1}`;
        button.setAttribute('aria-haspopup', 'dialog');
        button.setAttribute('aria-expanded', 'false');
        button.innerHTML = `
            <span class="date-field-text" data-date-text></span>
            <span class="date-field-icon" aria-hidden="true">
                <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
                    <rect x="3" y="5" width="18" height="16" rx="1"></rect>
                    <path d="M8 3v4M16 3v4M3 10h18"></path>
                </svg>
            </span>
        `;

        const parent = input.parentNode;
        parent.insertBefore(wrapper, input);
        wrapper.append(button, input);
        input.type = 'hidden';
        input.setAttribute('data-datepicker-value', '');
        if (required) input.setAttribute('required', '');

        const label = originalId
            ? Array.from(document.querySelectorAll('label[for]')).find((item) => item.htmlFor === originalId)
            : null;
        if (label) {
            label.htmlFor = button.id;
        } else {
            const field = wrapper.closest('.field');
            const fallbackLabel = field ? field.querySelector('label') : null;
            if (fallbackLabel) fallbackLabel.htmlFor = button.id;
        }

        const textEl = button.querySelector('[data-date-text]');

        function updateDisplay() {
            const formatted = formatRu(input.value);
            textEl.textContent = formatted || placeholder;
            button.classList.toggle('is-placeholder', !formatted);
            button.setAttribute(
                'aria-label',
                formatted ? `Выбранная дата: ${formatted}` : 'Выберите дату'
            );
        }

        function setValue(value, config = {}) {
            let iso = '';
            if (value instanceof Date) {
                iso = toIso(value);
            } else if (value) {
                iso = parseIso(value) ? String(value) : '';
            }
            input.value = iso;
            updateDisplay();
            if (config.emit) {
                input.dispatchEvent(new Event('input', { bubbles: true }));
                input.dispatchEvent(new Event('change', { bubbles: true }));
            }
        }

        const controller = {
            input,
            wrapper,
            button,
            getValue: () => input.value,
            setValue,
            getMin: () => minValue,
            getMax: () => maxValue,
            setMin(value) {
                minValue = value || '';
                input.setAttribute('min', minValue);
                if (active === controller && popover && !popover.hidden) render();
            },
            setMax(value) {
                maxValue = value || '';
                input.setAttribute('max', maxValue);
                if (active === controller && popover && !popover.hidden) render();
            },
            open: () => open(controller),
            close,
            focus: () => button.focus()
        };

        controller.setValue(initialValue);
        button.addEventListener('click', () => open(controller));
        input.addEventListener('change', updateDisplay);
        if (input.disabled) button.disabled = true;

        controllers.set(input, controller);
        if (originalId) byId.set(originalId, controller);
        return controller;
    }

    function resolve(target) {
        if (!target) return null;
        if (typeof target === 'string') {
            const input = document.getElementById(target);
            return input ? controllers.get(input) || attach(input) : null;
        }
        return controllers.get(target) || attach(target);
    }

    function initAll(root = document) {
        root.querySelectorAll('input[type="date"][data-datepicker]').forEach((input) => {
            attach(input);
        });
    }

    window.STA = window.STA || {};
    window.STA.datepicker = {
        attach,
        init: initAll,
        get: (input) => controllers.get(input) || byId.get(input) || null,
        getById: (id) => byId.get(id) || null,
        setValue: (target, value, config = {}) => {
            const controller = resolve(target);
            if (controller) controller.setValue(value, config);
        },
        setMin: (target, value) => {
            const controller = resolve(target);
            if (controller) controller.setMin(value);
        },
        setMax: (target, value) => {
            const controller = resolve(target);
            if (controller) controller.setMax(value);
        },
        close,
        formatRu,
        parseIso,
        toIso,
        todayIso
    };

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', () => initAll());
    } else {
        initAll();
    }
})();
