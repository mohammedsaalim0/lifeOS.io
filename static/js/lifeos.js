/**
 * Shared client-side utilities for LifeOS: CSRF fetch, cache-busting, animations, toasts & calendar helpers.
 */
window.LifeOS = (() => {
    let activeRequests = 0;

    if (window.Chart && window.Chart.defaults) {
        window.Chart.defaults.animation = {
            duration: 700,
            easing: 'easeOutQuart',
        };
    }

    function setLoader(running) {
        const bar = document.getElementById('lifeosTopLoader');
        if (!bar) return;
        if (running) {
            activeRequests += 1;
            bar.classList.add('active');
            bar.style.width = '72%';
        } else {
            activeRequests = Math.max(0, activeRequests - 1);
            if (activeRequests === 0) {
                bar.style.width = '100%';
                setTimeout(() => {
                    if (activeRequests === 0) {
                        bar.classList.remove('active');
                        bar.style.width = '0';
                    }
                }, 220);
            }
        }
    }

    function getCookie(name) {
        const cookies = document.cookie ? document.cookie.split(';') : [];
        for (let i = 0; i < cookies.length; i++) {
            const cookie = cookies[i].trim();
            if (cookie.startsWith(name + '=')) {
                return decodeURIComponent(cookie.substring(name.length + 1));
            }
        }
        return '';
    }

    function withCacheBuster(url) {
        const sep = url.includes('?') ? '&' : '?';
        return `${url}${sep}_ts=${Date.now()}`;
    }

    async function apiFetch(url, options = {}) {
        const method = (options.method || 'GET').toUpperCase();
        const headers = Object.assign(
            { 'Accept': 'application/json' },
            options.headers || {}
        );

        let targetUrl = url;
        const fetchOptions = Object.assign({}, options, { method, headers });

        if (method === 'GET' || method === 'HEAD') {
            targetUrl = withCacheBuster(url);
            fetchOptions.cache = 'no-store';
        } else {
            headers['X-CSRFToken'] = getCookie('csrftoken');
            if (options.body && typeof options.body === 'object' && !(options.body instanceof FormData)) {
                headers['Content-Type'] = 'application/json';
                fetchOptions.body = JSON.stringify(options.body);
            }
        }

        setLoader(true);
        try {
            const resp = await fetch(targetUrl, fetchOptions);
            let data = null;
            try {
                data = await resp.json();
            } catch (_) {
                data = null;
            }
            if (!resp.ok) {
                const message = (data && data.error) ? data.error : `Request failed (${resp.status})`;
                const err = new Error(message);
                err.status = resp.status;
                throw err;
            }
            return data;
        } finally {
            setLoader(false);
        }
    }

    function animateNumber(el, targetValue, suffix = '', decimals = 0, duration = 520) {
        if (!el) return;
        const target = Number(targetValue) || 0;
        const current = parseFloat(el.dataset.animVal ?? el.textContent) || 0;
        if (Math.abs(current - target) < 0.05) {
            el.textContent = `${target.toFixed(decimals)}${suffix}`;
            el.dataset.animVal = String(target);
            return;
        }
        const start = performance.now();
        function frame(now) {
            const progress = Math.min(1, (now - start) / duration);
            const eased = 1 - Math.pow(1 - progress, 3);
            const value = current + (target - current) * eased;
            el.textContent = `${value.toFixed(decimals)}${suffix}`;
            if (progress < 1) {
                requestAnimationFrame(frame);
            } else {
                el.textContent = `${target.toFixed(decimals)}${suffix}`;
                el.dataset.animVal = String(target);
            }
        }
        requestAnimationFrame(frame);
    }

    function animateRing(ringEl, targetPct, duration = 650) {
        if (!ringEl) return;
        const target = Math.max(0, Math.min(100, Number(targetPct) || 0));
        const current = parseFloat(ringEl.dataset.animPct ?? ringEl.style.getPropertyValue('--pct')) || 0;
        const start = performance.now();
        function frame(now) {
            const progress = Math.min(1, (now - start) / duration);
            const eased = 1 - Math.pow(1 - progress, 3);
            const val = current + (target - current) * eased;
            ringEl.style.setProperty('--pct', val.toFixed(2));
            if (progress < 1) {
                requestAnimationFrame(frame);
            } else {
                ringEl.style.setProperty('--pct', String(target));
                ringEl.dataset.animPct = String(target);
            }
        }
        requestAnimationFrame(frame);
    }

    function applyStagger(container) {
        if (!container) return;
        const items = container.querySelectorAll('.tracker-item');
        items.forEach((item, index) => {
            item.style.setProperty('--item-i', index);
        });
    }

    function setupMotionObservers() {
        const listIds = [
            'agendaList',
            'dietMealList',
            'exerciseSessionList',
            'workoutRoutinesList',
            'workTaskList',
            'recordsHistoryList',
            'missedItemsList',
            'completedItemsList',
        ];
        listIds.forEach((id) => {
            const el = document.getElementById(id);
            if (!el) return;
            applyStagger(el);
            const observer = new MutationObserver(() => applyStagger(el));
            observer.observe(el, { childList: true });
        });

        // Smooth exit fade when switching sidebar pages
        const mainContent = document.querySelector('.lifeos-content');
        document.querySelectorAll('.lifeos-nav-link').forEach((link) => {
            link.addEventListener('click', (e) => {
                if (e.metaKey || e.ctrlKey || e.shiftKey || link.classList.contains('active')) return;
                if (mainContent) mainContent.classList.add('is-leaving');
                setLoader(true);
            });
        });
    }

    document.addEventListener('DOMContentLoaded', setupMotionObservers);

    function escapeHtml(str) {
        if (str === null || str === undefined) return '';
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    function showToast(message, variant = 'success') {
        const container = document.getElementById('lifeosToastContainer');
        if (!container) return;
        const bgClass = variant === 'danger' ? 'text-bg-danger' : (variant === 'info' ? 'text-bg-primary' : 'text-bg-dark');
        const el = document.createElement('div');
        el.className = `toast align-items-center ${bgClass} border-0 shadow`;
        el.setAttribute('role', 'alert');
        el.innerHTML = `
            <div class="d-flex">
                <div class="toast-body">${escapeHtml(message)}</div>
                <button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast"></button>
            </div>
        `;
        container.appendChild(el);
        const toast = new bootstrap.Toast(el, { delay: 3200 });
        toast.show();
        el.addEventListener('hidden.bs.toast', () => el.remove());
    }

    function createCalendar(element, config) {
        const calendar = new FullCalendar.Calendar(element, Object.assign({
            initialView: 'dayGridMonth',
            height: 'auto',
            headerToolbar: {
                left: 'prev,next today',
                center: 'title',
                right: 'dayGridMonth,timeGridWeek,timeGridDay'
            },
            buttonText: {
                today: 'Today',
                month: 'Month',
                week: 'Week',
                day: 'Day'
            },
            navLinks: true,
            editable: true,
            dayMaxEvents: 3,
            nowIndicator: true,
        }, config));
        calendar.render();
        return calendar;
    }

    function formatDateRangeLabel(period, startStr, endStr) {
        if (!startStr) return 'All Time';
        if (period === 'daily' || startStr === endStr) return startStr;
        return `${startStr} to ${endStr}`;
    }

    return {
        apiFetch,
        animateNumber,
        animateRing,
        applyStagger,
        escapeHtml,
        showToast,
        createCalendar,
        formatDateRangeLabel,
    };
})();
