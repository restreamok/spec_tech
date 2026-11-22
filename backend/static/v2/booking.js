(() => {
    const modal = document.getElementById('bookingModal');
    if (!modal) return;

    const startTimeSelect = document.getElementById('modalStartTime');
    const hoursSelect = document.getElementById('modalHours');
    const rentalModeInput = document.getElementById('modalRentalMode');
    const submitBtn = document.getElementById('submitOrderBtn');
    const form = document.getElementById('bookingForm');
    const startInput = document.getElementById('modalStartDate');
    const endInput = document.getElementById('modalEndDate');
    const deliveryTimeInput = document.getElementById('modalDeliveryTime');
    const deliveryTimeField = document.getElementById('modalDeliveryTimeField');
    const quantityInput = document.getElementById('modalQuantity');
    const availabilityField = document.getElementById('modalAvailabilityField');
    const availabilityText = document.getElementById('modalAvailabilityText');
    let availabilityTimer = null;
    let availabilityRequest = 0;
    let lastAvailability = null;

    if (window.STA && window.STA.datepicker) {
        window.STA.datepicker.attach(startInput);
        window.STA.datepicker.attach(endInput);
    }

    function setDate(input, value, config) {
        if (window.STA && window.STA.datepicker) {
            window.STA.datepicker.setValue(input, value, config);
        } else {
            input.value = value;
        }
    }

    function setDateMin(input, value) {
        if (window.STA && window.STA.datepicker) {
            window.STA.datepicker.setMin(input, value);
        }
    }

    function todayIso() {
        if (window.STA && window.STA.datepicker) return window.STA.datepicker.todayIso();
        return new Date().toISOString().split('T')[0];
    }

    const toast = (message, type) => {
        if (typeof window.showToast === 'function') {
            window.showToast(message, type);
        } else if (type === 'error') {
            console.error(message);
        }
    };

    function minutesOf(timeValue) {
        const parts = String(timeValue || '10:00').split(':');
        return Number(parts[0]) * 60 + Number(parts[1]);
    }

    function hoursLimit(startTime) {
        return Math.min(12, Math.max(2, Math.floor((20 * 60 - minutesOf(startTime)) / 60)));
    }

    function currentQuantity() {
        if (!quantityInput) return 1;
        const max = Math.max(1, Number(quantityInput.max) || 1);
        return Math.min(Math.max(1, Number(quantityInput.value) || 1), max);
    }

    function buildAvailabilityParams() {
        const equipmentId = Number(document.getElementById('modalEquipId').value) || 0;
        if (!equipmentId || !startInput.value) return null;

        if (rentalModeInput.value === 'HOURLY') {
            if (!startTimeSelect.value || !hoursSelect.value) return null;
            return {
                equipment_id: equipmentId,
                start_date: startInput.value,
                end_date: startInput.value,
                rental_mode: 'HOURLY',
                start_time: startTimeSelect.value,
                hours_count: Number(hoursSelect.value) || 2,
                quantity: currentQuantity()
            };
        }

        if (!endInput.value || endInput.value < startInput.value) return null;
        return {
            equipment_id: equipmentId,
            start_date: startInput.value,
            end_date: endInput.value,
            rental_mode: 'SHIFT',
            quantity: currentQuantity()
        };
    }

    function showAvailability(message, tone) {
        if (!availabilityField || !availabilityText) return;
        if (!message) {
            availabilityField.hidden = true;
            availabilityText.textContent = '';
            return;
        }
        availabilityField.hidden = false;
        availabilityText.textContent = message;
        availabilityText.style.fontWeight = '600';
        availabilityText.style.padding = '9px 11px';
        availabilityText.style.borderRadius = '8px';
        availabilityText.style.margin = '0';
        if (tone === 'ok') {
            availabilityText.style.color = '#1b6b3a';
            availabilityText.style.background = '#eaf7ef';
        } else if (tone === 'bad') {
            availabilityText.style.color = '#9b1c1c';
            availabilityText.style.background = '#fff1f0';
        } else {
            availabilityText.style.color = '#665200';
            availabilityText.style.background = '#fff8e1';
        }
    }

    async function refreshAvailability(force) {
        const params = buildAvailabilityParams();
        if (!params) {
            lastAvailability = null;
            showAvailability('', null);
            return null;
        }

        const requestId = ++availabilityRequest;
        showAvailability('Проверяем занятость на выбранное время…', 'wait');
        try {
            const result = await window.STA.checkAvailability(params);
            if (requestId !== availabilityRequest) return lastAvailability;
            lastAvailability = result;
            if (result.available) {
                showAvailability(
                    `Свободно ${result.available_units} из ${result.units_count} ед. на выбранное время.`,
                    'ok'
                );
            } else {
                showAvailability(
                    `На выбранное время свободно ${result.available_units} из ${result.units_count} ед. `
                    + `Уменьшите количество или выберите другое время.`,
                    'bad'
                );
            }
            return result;
        } catch (error) {
            if (requestId !== availabilityRequest) return lastAvailability;
            lastAvailability = null;
            showAvailability('Не удалось проверить занятость. Проверим ещё раз при отправке заявки.', 'wait');
            return null;
        }
    }

    function scheduleAvailabilityCheck() {
        if (availabilityTimer) window.clearTimeout(availabilityTimer);
        availabilityTimer = window.setTimeout(() => {
            refreshAvailability(true);
        }, 250);
    }

    function renderHourOptions(preferred) {
        const limit = hoursLimit(startTimeSelect.value);
        const previous = preferred !== undefined ? Number(preferred) : (Number(hoursSelect.value) || 2);
        const chosen = Math.min(Math.max(2, previous), limit);

        const fragment = document.createDocumentFragment();
        for (let hours = 2; hours <= limit; hours += 1) {
            const option = document.createElement('option');
            option.value = String(hours);
            option.textContent = hours + ' ч';
            fragment.appendChild(option);
        }
        hoursSelect.replaceChildren(fragment);
        hoursSelect.value = String(chosen);
    }

    function renderStartTimeOptions() {
        for (let hour = 8; hour <= 18; hour += 1) {
            const option = document.createElement('option');
            option.value = String(hour).padStart(2, '0') + ':00';
            option.textContent = option.value;
            startTimeSelect.appendChild(option);
        }
        startTimeSelect.value = '10:00';
        renderHourOptions(4);
    }

    renderStartTimeOptions();

    startTimeSelect.addEventListener('change', () => {
        renderHourOptions();
        recalculateEstimate();
        scheduleAvailabilityCheck();
    });

    function setRentalMode(mode) {
        rentalModeInput.value = mode;
        const isHourly = mode === 'HOURLY';

        document.querySelectorAll('#modalModeSwitch button').forEach((button) => {
            const active = button.dataset.mode === mode;
            button.classList.toggle('is-active', active);
            button.setAttribute('aria-pressed', active ? 'true' : 'false');
        });

        document.getElementById('modalEndDateField').hidden = isHourly;
        document.getElementById('modalEndDate').required = !isHourly;
        document.getElementById('modalStartTimeField').hidden = !isHourly;
        startTimeSelect.required = isHourly;
        document.getElementById('modalHoursField').hidden = !isHourly;
        hoursSelect.required = isHourly;
        deliveryTimeField.hidden = isHourly;
        deliveryTimeInput.required = !isHourly;
        document.getElementById('modalStartDateLabel').innerHTML = isHourly
            ? 'Дата работы <span class="req">*</span>'
            : 'Дата начала <span class="req">*</span>';
        document.getElementById('modalModeNote').textContent = isHourly
            ? 'По часам: от 2 до 12 часов в пределах одного дня. Работа — с 08:00 до 20:00, подача — ко времени начала.'
            : 'Смена — 8 часов работы на объекте. Подача — с 08:00 до 12:00.';

        if (isHourly) {
            renderHourOptions();
        }

        if (isHourly) {
            const startDate = startInput.value;
            if (startDate) {
                setDate(endInput, startDate);
            }
        }
        recalculateEstimate();
        if (!modal.classList.contains('hidden')) {
            scheduleAvailabilityCheck();
        }
    }

    function open(data) {
        const user = typeof window.getCurrentUser === 'function' ? window.getCurrentUser() : null;
        if (!user || !user.email) {
            toast('Для оформления заявки на аренду войдите в аккаунт', 'warning');
            window.setTimeout(() => {
                window.location.href = '/login?next=' + encodeURIComponent(window.location.pathname + window.location.search);
            }, 900);
            return;
        }

        document.getElementById('modalEquipId').value = data.id;
        document.getElementById('modalEquipName').textContent = data.name || 'Спецтехника';
        document.getElementById('modalPricePerShift').value = Number(data.price) || 0;
        document.getElementById('modalPricePerHour').value = Number(data.price_hour) || 0;
        document.getElementById('modalDeliveryPrice').value = Number(data.delivery_price) || 0;
        document.getElementById('modalDeliveryType').value = data.delivery_type || '';

        document.querySelector('#modalModeSwitch [data-mode="SHIFT"]').textContent =
            'Смена 8 ч · ' + (Number(data.price) || 0).toFixed(0) + ' BYN';
        document.querySelector('#modalModeSwitch [data-mode="HOURLY"]').textContent =
            'По часам · ' + (Number(data.price_hour) || 0).toFixed(0) + ' BYN/ч';

        setRentalMode('SHIFT');

        const today = new Date((modal.dataset.today || todayIso()) + 'T00:00:00');
        const tomorrow = new Date(today);
        tomorrow.setDate(tomorrow.getDate() + 1);
        const dayAfter = new Date(today);
        dayAfter.setDate(dayAfter.getDate() + 2);

        const toLocalIso = (value) => {
            const year = value.getFullYear();
            const month = String(value.getMonth() + 1).padStart(2, '0');
            const day = String(value.getDate()).padStart(2, '0');
            return `${year}-${month}-${day}`;
        };

        setDateMin(startInput, toLocalIso(today));
        setDate(startInput, toLocalIso(tomorrow));
        setDate(endInput, toLocalIso(dayAfter));
        setDateMin(endInput, toLocalIso(tomorrow));
        document.getElementById('modalContactName').value = user.full_name_or_company || '';
        document.getElementById('modalContactPhone').value = user.phone || '';

        const unitsCount = Math.max(1, Number(data.units_count) || 1);
        quantityInput.max = String(unitsCount);
        quantityInput.value = '1';
        document.getElementById('modalQuantityNote').textContent = 'В парке ' + unitsCount + ' ед.';
        lastAvailability = null;
        showAvailability('', null);

        if (window.STA && window.STA.formValidation) {
            window.STA.formValidation.clearForm(form);
        }

        const withoutOpBlock = document.getElementById('withoutOperatorBlock');
        const reqDocEl = document.getElementById('operatorDocReq');
        const checkEl = document.getElementById('modalWithoutOp');
        checkEl.checked = false;
        toggleLicenseUpload(false);

        if (data.allow_without_operator) {
            withoutOpBlock.classList.remove('hidden');
            reqDocEl.textContent = `Требуется квалификационный документ: ${data.required_doc || 'Удостоверение машиниста соответствующей категории'}`;
        } else {
            withoutOpBlock.classList.add('hidden');
        }

        submitBtn.disabled = false;
        submitBtn.textContent = 'Подтвердить и отправить заявку';

        recalculateEstimate();
        modal.classList.remove('hidden');
        document.body.style.overflow = 'hidden';
        scheduleAvailabilityCheck();
    }

    function close() {
        if (window.STA && window.STA.datepicker) window.STA.datepicker.close();
        modal.classList.add('hidden');
        document.body.style.overflow = '';
    }

    function toggleLicenseUpload(checked) {
        document.getElementById('licenseUploadField').classList.toggle('hidden', !checked);
    }

    function recalculateEstimate() {
        const mode = rentalModeInput.value;
        const startStr = document.getElementById('modalStartDate').value;
        const endStr = document.getElementById('modalEndDate').value;
        const shiftPrice = parseFloat(document.getElementById('modalPricePerShift').value) || 0;
        const hourPrice = parseFloat(document.getElementById('modalPricePerHour').value) || 0;
        const delivPrice = parseFloat(document.getElementById('modalDeliveryPrice').value) || 0;
        const quantity = currentQuantity();

        if (!startStr) return;

        const countEl = document.getElementById('calcShiftsCount');
        const unitEl = document.getElementById('calcUnitLabel');
        const costEl = document.getElementById('calcShiftsCost');
        const savingsRow = document.getElementById('calcSavingsRow');
        const savingsEl = document.getElementById('calcSavings');

        let workCost = 0;

        if (mode === 'HOURLY') {
            if (!hourPrice) {
                countEl.textContent = 'Нет тарифа';
                unitEl.textContent = '';
                costEl.textContent = '—';
                savingsRow.hidden = true;
                return;
            }

            const startMinutes = Number(startTimeSelect.value.split(':')[0]) * 60
                + Number(startTimeSelect.value.split(':')[1]);
            const maxHours = Math.floor((20 * 60 - startMinutes) / 60);
            let hours = Number(hoursSelect.value) || 2;
            if (hours > maxHours) {
                hours = Math.max(2, maxHours);
                hoursSelect.value = String(hours);
            }

            const endMinutes = startMinutes + hours * 60;
            const endTime = String(Math.floor(endMinutes / 60)).padStart(2, '0') + ':'
                + String(endMinutes % 60).padStart(2, '0');

            workCost = hourPrice * hours;
            countEl.textContent = hours + ' ч' + (quantity > 1 ? ' × ' + quantity + ' ед.' : '');
            unitEl.textContent = startTimeSelect.value + '–' + endTime;
            costEl.textContent = (workCost * quantity).toFixed(2) + ' BYN';

            const saving = Math.max(0, workCost - shiftPrice) * quantity;
            savingsRow.hidden = saving <= 0;
            savingsEl.textContent = saving.toFixed(2) + ' BYN';
        } else {
            if (!endStr) return;
            const start = new Date(startStr);
            const end = new Date(endStr);
            if (end < start) {
                countEl.textContent = 'Ошибка дат';
                unitEl.textContent = '';
                costEl.textContent = '—';
                savingsRow.hidden = true;
                return;
            }

            const shifts = Math.ceil(Math.abs(end - start) / (1000 * 60 * 60 * 24)) + 1;
            workCost = shifts * shiftPrice;
            countEl.textContent = shifts + ' ' + (shifts === 1 ? 'смена' : 'смены')
                + (quantity > 1 ? ' × ' + quantity + ' ед.' : '');
            unitEl.textContent = (shifts * 8) + ' ч';
            costEl.textContent = (workCost * quantity).toFixed(2) + ' BYN';
            savingsRow.hidden = true;
        }

        const total = workCost * quantity + delivPrice * quantity;
        const vat = total * 20 / 120;

        document.getElementById('calcDeliveryCost').textContent = (delivPrice * quantity).toFixed(2) + ' BYN';
        document.getElementById('calcTotalCost').textContent = total.toFixed(2) + ' BYN';
        document.getElementById('calcVatAmount').textContent = vat.toFixed(2) + ' BYN';
    }

    async function submitBooking(event) {
        event.preventDefault();

        const isHourlyMode = rentalModeInput.value === 'HOURLY';
        const deliveryDateForCheck = startInput.value;
        const deliveryTimeForCheck = isHourlyMode ? startTimeSelect.value : deliveryTimeInput.value;
        const customErrors = [];

        if (
            !isHourlyMode
            && startInput.value
            && endInput.value
            && endInput.value < startInput.value
        ) {
            customErrors.push({
                input: endInput,
                message: 'Дата окончания не может быть раньше даты начала'
            });
        }

        if (!isHourlyMode && deliveryTimeInput.value
            && (deliveryTimeInput.value < '08:00' || deliveryTimeInput.value > '12:00')) {
            customErrors.push({
                input: deliveryTimeInput,
                message: 'Время подачи для смены — с 08:00 до 12:00'
            });
        }

        if (deliveryDateForCheck && deliveryTimeForCheck) {
            const deliveryMoment = new Date(`${deliveryDateForCheck}T${deliveryTimeForCheck}:00`);
            if (deliveryMoment < new Date()) {
                customErrors.push({
                    input: isHourlyMode ? startTimeSelect : deliveryTimeInput,
                    message: isHourlyMode
                        ? 'Время начала не может быть в прошлом'
                        : 'Дата и время подачи не могут быть в прошлом'
                });
            }
        }

        if (window.STA && window.STA.formValidation) {
            const validation = window.STA.formValidation.validateForm(form, {
                custom: () => customErrors
            });
            if (!validation.valid) return;
        }

        const availability = await refreshAvailability(true);
        if (availability && !availability.available) {
            toast(
                'На выбранное время свободно ' + availability.available_units + ' из '
                + availability.units_count + ' ед. Уменьшите количество или выберите другое время.',
                'error'
            );
            return;
        }

        submitBtn.disabled = true;
        submitBtn.textContent = 'Оформление...';

        const equipId = parseInt(document.getElementById('modalEquipId').value, 10);
        const startDate = document.getElementById('modalStartDate').value;
        const endDate = document.getElementById('modalEndDate').value;
        const deliveryTime = document.getElementById('modalDeliveryTime').value;
        const siteAddress = document.getElementById('modalSiteAddress').value;
        const contactName = document.getElementById('modalContactName').value;
        const contactPhone = document.getElementById('modalContactPhone').value;
        const withoutOp = document.getElementById('modalWithoutOp').checked;
        const delivType = document.getElementById('modalDeliveryType').value;
        const licenseFileInput = document.getElementById('modalLicenseFile');
        const rentalMode = document.getElementById('modalRentalMode').value;
        const startTime = document.getElementById('modalStartTime').value;
        const hoursCount = Number(document.getElementById('modalHours').value);

        const item = {
            equipment_id: equipId,
            quantity: currentQuantity(),
            rental_mode: rentalMode,
            start_date: startDate,
            without_operator: withoutOp
        };
        if (rentalMode === 'HOURLY') {
            item.end_date = startDate;
            item.start_time = startTime;
            item.hours_count = hoursCount;
        } else {
            item.end_date = endDate;
        }

        const effectiveDeliveryTime = rentalMode === 'HOURLY' ? startTime : deliveryTime;

        const payload = {
            site_address: siteAddress,
            contact_name: contactName,
            contact_phone: contactPhone,
            delivery_datetime: `${startDate}T${effectiveDeliveryTime}:00`,
            customer_notes: withoutOp ? 'Заявка с арендой без машиниста (удостоверение прикреплено)' : 'Аренда с экипажем компании',
            items: [item]
        };

        try {
            const res = await window.apiFetch('/api/v1/orders', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload)
            });

            if (!res.ok) {
                const err = await res.json();
                throw new Error(window.apiErrorMessage(err, 'Ошибка создания заказа'));
            }

            const createdOrder = await res.json();
            const orderId = createdOrder.id;
            const itemId = createdOrder.items[0].id;

            if (withoutOp && licenseFileInput.files && licenseFileInput.files[0]) {
                const formData = new FormData();
                formData.append('file', licenseFileInput.files[0]);
                await window.apiFetch(`/api/v1/orders/${orderId}/items/${itemId}/document`, {
                    method: 'POST',
                    body: formData
                });
            }

            toast(`Заказ #${createdOrder.order_number} успешно отправлен диспетчеру!`, 'success');
            close();
            window.setTimeout(() => window.location.href = '/cabinet', 1000);
        } catch (err) {
            toast(err.message, 'error');
            submitBtn.disabled = false;
            submitBtn.textContent = 'Подтвердить и отправить заявку';
        }
    }

    document.querySelectorAll('#modalModeSwitch button').forEach((button) => {
        button.addEventListener('click', () => setRentalMode(button.dataset.mode));
    });

    startInput.addEventListener('change', () => {
        if (startInput.value) setDateMin(endInput, startInput.value);
        if (rentalModeInput.value === 'HOURLY') {
            setDate(endInput, startInput.value);
        } else if (endInput.value && startInput.value && endInput.value < startInput.value) {
            setDate(endInput, startInput.value);
        }
        recalculateEstimate();
        scheduleAvailabilityCheck();
    });

    [endInput, hoursSelect, quantityInput].forEach((element) => {
        element.addEventListener('change', scheduleAvailabilityCheck);
    });

    modal.addEventListener('click', (event) => {
        if (event.target === event.currentTarget) close();
    });

    document.addEventListener('keydown', (event) => {
        if (event.key === 'Escape' && !modal.classList.contains('hidden')) {
            close();
        }
    });

    window.setRentalMode = setRentalMode;
    window.closeBookingModal = close;
    window.toggleLicenseUpload = toggleLicenseUpload;
    window.recalculateEstimate = recalculateEstimate;
    window.submitBooking = submitBooking;

    window.STA = window.STA || {};
    window.STA.booking = { open: open, close: close };
})();
