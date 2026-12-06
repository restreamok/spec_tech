/* СпецТехАренда — кастомная валидация форм с подсказками в стиле сайта. */
(() => {
    'use strict';

    const watchedForms = new WeakSet();
    let errorSequence = 0;

    function labelText(input) {
        const control = controlOf(input);
        const id = (control && control.id) || input.id;
        if (!id) return '';
        const label = Array.from(document.querySelectorAll('label[for]'))
            .find((item) => item.htmlFor === id);
        if (!label) return '';
        return label.textContent.replace(/\s*\*\s*$/, '').trim();
    }

    function fieldOf(input) {
        return input.closest('.field') || input.parentElement;
    }

    function controlOf(input) {
        const field = fieldOf(input);
        if (input.type === 'hidden' && field) {
            return field.querySelector('.date-field-control') || input;
        }
        return input;
    }

    function errorElement(input) {
        const field = fieldOf(input);
        if (!field) return null;

        let error = field.querySelector('.field-error');
        if (!error) {
            error = document.createElement('p');
            error.className = 'field-error';
            error.id = input.id ? `${input.id}__error` : `field-error-${errorSequence += 1}`;
            error.hidden = true;
            field.appendChild(error);
        }
        return error;
    }

    function isSkipped(input) {
        if (input.disabled) return true;
        if (input.closest('[hidden], .hidden')) return true;
        if (input.type === 'hidden' && !input.hasAttribute('data-datepicker-value')) return true;
        return false;
    }

    function setError(input, message) {
        const field = fieldOf(input);
        const error = errorElement(input);
        if (!field || !error) return;

        field.classList.add('is-invalid');
        input.setAttribute('aria-invalid', 'true');
        error.textContent = message;
        error.hidden = false;

        const control = controlOf(input);
        if (control && control !== input) {
            control.setAttribute('aria-describedby', error.id);
        } else {
            input.setAttribute('aria-describedby', error.id);
        }
    }

    function clearError(input) {
        const field = fieldOf(input);
        if (!field) return;

        const error = field.querySelector('.field-error');
        field.classList.remove('is-invalid');
        input.removeAttribute('aria-invalid');

        const control = controlOf(input);
        if (control && control !== input) control.removeAttribute('aria-describedby');
        else input.removeAttribute('aria-describedby');

        if (!error) return;
        error.textContent = '';
        error.hidden = true;
    }

    function errorText(input) {
        const error = errorElement(input);
        return error && !error.hidden ? error.textContent : '';
    }

    function focusField(input) {
        const control = controlOf(input);
        if (!control) return;
        try {
            control.focus({ preventScroll: true });
        } catch (error) {
            control.focus();
        }
        if (typeof control.scrollIntoView === 'function') {
            control.scrollIntoView({ block: 'center', behavior: 'smooth' });
        }
    }

    function validateField(input) {
        if (isSkipped(input)) {
            clearError(input);
            return true;
        }

        const value = String(input.value || '').trim();
        const required = input.required || input.hasAttribute('data-validate');

        if (required && !value) {
            const label = labelText(input);
            setError(
                input,
                input.dataset.errorRequired
                || (label ? `Заполните поле «${label}»` : 'Заполните обязательное поле')
            );
            return false;
        }

        if (value && input.minLength > 0 && value.length < input.minLength) {
            setError(
                input,
                input.dataset.errorMin
                || `Введите не менее ${input.minLength} символов`
            );
            return false;
        }

        if (value && input.type === 'email' && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value)) {
            setError(
                input,
                input.dataset.errorEmail
                || 'Введите корректный email, например name@company.by'
            );
            return false;
        }

        clearError(input);
        return true;
    }

    function renderSummary(form, errors) {
        const summary = form.querySelector('[data-form-errors]');
        if (!summary) return;

        if (!errors.length) {
            summary.hidden = true;
            summary.replaceChildren();
            return;
        }

        const title = document.createElement('strong');
        title.textContent = 'Проверьте поля';

        const list = document.createElement('ul');
        errors.forEach(({ message }) => {
            const item = document.createElement('li');
            item.textContent = message;
            list.appendChild(item);
        });

        summary.replaceChildren(title, list);
        summary.hidden = false;
    }

    function watchForm(form) {
        if (watchedForms.has(form)) return;
        watchedForms.add(form);

        const onEdit = (event) => {
            const input = event.target;
            if (!(input instanceof HTMLElement)) return;
            if (!input.matches('input, select, textarea')) return;
            clearError(input);
            const summary = form.querySelector('[data-form-errors]');
            if (summary) summary.hidden = true;
        };

        form.addEventListener('input', onEdit);
        form.addEventListener('change', onEdit);
    }

    function validateForm(form, options = {}) {
        if (!form) return { valid: true, errors: [] };
        watchForm(form);

        const fields = Array.from(form.querySelectorAll('input, select, textarea'));
        fields.forEach((input) => clearError(input));

        const errors = [];
        const seen = new Set();

        fields.forEach((input) => {
            if (isSkipped(input)) return;
            if (!input.required && !input.hasAttribute('data-validate')) return;
            if (!validateField(input)) {
                errors.push({ input, message: errorText(input) });
                seen.add(input);
            }
        });

        if (typeof options.custom === 'function') {
            const customErrors = options.custom() || [];
            customErrors.forEach(({ input, message }) => {
                if (!input || !message) return;
                if (seen.has(input)) return;
                setError(input, message);
                errors.push({ input, message });
                seen.add(input);
            });
        }

        renderSummary(form, errors);
        if (errors.length) focusField(errors[0].input);

        return { valid: errors.length === 0, errors };
    }

    function clearForm(form) {
        if (!form) return;
        form.querySelectorAll('input, select, textarea').forEach((input) => clearError(input));
        const summary = form.querySelector('[data-form-errors]');
        if (summary) {
            summary.hidden = true;
            summary.replaceChildren();
        }
    }

    window.STA = window.STA || {};
    window.STA.formValidation = {
        validateForm,
        validateField,
        setError,
        clearError,
        clearForm,
        focusField,
        watchForm
    };
})();
