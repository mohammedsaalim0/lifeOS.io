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
        // Hoist Bootstrap modals to <body> so parent backdrop-filter/animation never traps them behind .modal-backdrop
        document.querySelectorAll('.modal').forEach((modalEl) => {
            if (modalEl.parentElement !== document.body) {
                document.body.appendChild(modalEl);
            }
        });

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

    function initFullScreenBackground() {
        const canvas = document.getElementById('lifeosBgCanvas');
        if (!canvas) return;
        if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
            return;
        }
        const ctx = canvas.getContext('2d');
        if (!ctx) return;

        const palette = [
            'rgba(79, 70, 229, 0.34)',   // Indigo (Overall/Primary)
            'rgba(16, 185, 129, 0.30)',  // Emerald (Diet)
            'rgba(59, 130, 246, 0.30)',  // Blue (Exercise)
            'rgba(245, 158, 11, 0.22)',  // Amber (Work)
        ];

        let width = 0;
        let height = 0;
        let particles = [];
        let rafId = null;
        const mouse = { x: -9999, y: -9999, active: false };

        function resize() {
            const dpr = Math.min(window.devicePixelRatio || 1, 2);
            width = window.innerWidth;
            height = window.innerHeight;
            canvas.width = Math.floor(width * dpr);
            canvas.height = Math.floor(height * dpr);
            ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

            const targetCount = Math.max(22, Math.min(52, Math.floor((width * height) / 28000)));
            if (particles.length !== targetCount) {
                particles = Array.from({ length: targetCount }, (_, i) => ({
                    x: Math.random() * width,
                    y: Math.random() * height,
                    vx: (Math.random() - 0.5) * 0.42,
                    vy: (Math.random() - 0.5) * 0.42,
                    r: 1.8 + Math.random() * 2.6,
                    color: palette[i % palette.length],
                    phase: Math.random() * Math.PI * 2,
                }));
            }
        }

        function drawFrame(time) {
            ctx.clearRect(0, 0, width, height);
            const maxDist = 145;

            for (let i = 0; i < particles.length; i++) {
                const p = particles[i];
                p.x += p.vx;
                p.y += p.vy;

                if (p.x < -20) p.x = width + 20;
                else if (p.x > width + 20) p.x = -20;
                if (p.y < -20) p.y = height + 20;
                else if (p.y > height + 20) p.y = -20;

                if (mouse.active) {
                    const dx = p.x - mouse.x;
                    const dy = p.y - mouse.y;
                    const distSq = dx * dx + dy * dy;
                    if (distSq > 1 && distSq < 19600) {
                        const dist = Math.sqrt(distSq);
                        const force = (140 - dist) / 140;
                        p.x += (dx / dist) * force * 0.9;
                        p.y += (dy / dist) * force * 0.9;
                    }
                }

                const pulseR = p.r + Math.sin(time * 0.002 + p.phase) * 0.55;
                ctx.beginPath();
                ctx.arc(p.x, p.y, Math.max(1, pulseR), 0, Math.PI * 2);
                ctx.fillStyle = p.color;
                ctx.fill();

                for (let j = i + 1; j < particles.length; j++) {
                    const q = particles[j];
                    const dx = p.x - q.x;
                    const dy = p.y - q.y;
                    const dist = Math.hypot(dx, dy);
                    if (dist < maxDist) {
                        const alpha = (1 - dist / maxDist) * 0.14;
                        ctx.beginPath();
                        ctx.moveTo(p.x, p.y);
                        ctx.lineTo(q.x, q.y);
                        ctx.strokeStyle = `rgba(99, 102, 241, ${alpha.toFixed(3)})`;
                        ctx.lineWidth = 1;
                        ctx.stroke();
                    }
                }
            }

            rafId = requestAnimationFrame(drawFrame);
        }

        window.addEventListener('resize', resize);
        window.addEventListener('mousemove', (e) => {
            mouse.x = e.clientX;
            mouse.y = e.clientY;
            mouse.active = true;
        }, { passive: true });
        window.addEventListener('mouseleave', () => {
            mouse.active = false;
        });
        document.addEventListener('visibilitychange', () => {
            if (document.hidden && rafId) {
                cancelAnimationFrame(rafId);
                rafId = null;
            } else if (!document.hidden && !rafId) {
                rafId = requestAnimationFrame(drawFrame);
            }
        });

        resize();
        rafId = requestAnimationFrame(drawFrame);
    }

    document.addEventListener('DOMContentLoaded', () => {
        setupMotionObservers();
        initFullScreenBackground();
    });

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
