(() => {
  const THEME_KEY = "soobshchnik-theme";

  function getCsrfToken() {
    const input = document.querySelector("[name=csrfmiddlewaretoken]");
    if (input) return input.value;
    const cookie = document.cookie
      .split(";")
      .map((c) => c.trim())
      .find((c) => c.startsWith("csrftoken="));
    return cookie ? decodeURIComponent(cookie.split("=")[1]) : "";
  }

  function applyTheme(theme) {
    const next = theme === "dark" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", next);
    localStorage.setItem(THEME_KEY, next);
    document.querySelectorAll("[data-theme-toggle]").forEach((btn) => {
      btn.setAttribute(
        "aria-label",
        next === "dark" ? "Включить светлую тему" : "Включить тёмную тему"
      );
      btn.title = next === "dark" ? "Светлая тема" : "Тёмная тема";
      btn.classList.toggle("is-dark", next === "dark");
    });
  }

  function themeFillColor(theme) {
    return theme === "dark" ? "#0d1820" : "#e8eef4";
  }

  function prefersReducedMotion() {
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }

  async function switchThemeWithCircle(nextTheme) {
    const root = document.documentElement;
    if (prefersReducedMotion()) {
      applyTheme(nextTheme);
      return;
    }

    const x = window.innerWidth / 2;
    const y = window.innerHeight / 2;
    const endRadius = Math.hypot(
      Math.max(x, window.innerWidth - x),
      Math.max(y, window.innerHeight - y)
    );


    if (typeof document.startViewTransition === "function") {
      root.classList.add("theme-switching");
      try {
        const transition = document.startViewTransition(() => {
          applyTheme(nextTheme);
        });
        await transition.ready;
        root.animate(
          {
            clipPath: [
              `circle(0px at ${x}px ${y}px)`,
              `circle(${endRadius}px at ${x}px ${y}px)`,
            ],
          },
          {
            duration: 520,
            easing: "cubic-bezier(0.22, 1, 0.36, 1)",
            pseudoElement: "::view-transition-new(root)",
          }
        );
        await transition.finished;
      } catch (err) {
        applyTheme(nextTheme);
      } finally {
        root.classList.remove("theme-switching");
      }
      return;
    }


    const veil = document.createElement("div");
    veil.className = "theme-circle-veil";
    veil.style.setProperty("--theme-circle-x", `${x}px`);
    veil.style.setProperty("--theme-circle-y", `${y}px`);
    veil.style.setProperty("--theme-circle-color", themeFillColor(nextTheme));
    document.body.appendChild(veil);

    void veil.offsetWidth;
    veil.classList.add("is-expanding");

    await new Promise((resolve) => {
      const done = () => {
        veil.removeEventListener("transitionend", done);
        resolve();
      };
      veil.addEventListener("transitionend", done);
      window.setTimeout(resolve, 560);
    });

    applyTheme(nextTheme);
    veil.classList.add("is-done");
    window.setTimeout(() => veil.remove(), 180);
  }

  function initTheme() {
    const saved = localStorage.getItem(THEME_KEY);
    if (saved === "dark" || saved === "light") {
      applyTheme(saved);
    } else {
      applyTheme("light");
    }

    document.querySelectorAll("[data-theme-toggle]").forEach((btn) => {
      btn.addEventListener("click", (event) => {
        event.preventDefault();
        if (btn.disabled || document.documentElement.classList.contains("theme-switching")) {
          return;
        }
        const current = document.documentElement.getAttribute("data-theme") || "light";
        const next = current === "dark" ? "light" : "dark";
        btn.disabled = true;
        switchThemeWithCircle(next).finally(() => {
          btn.disabled = false;
        });
      });
    });
  }

  async function toggleLike(form) {
    const button = form.querySelector(".btn-like");
    const countEl = form.querySelector("[data-like-count]");
    if (!button || button.disabled) return;

    button.disabled = true;
    try {
      const response = await fetch(form.action, {
        method: "POST",
        headers: {
          "X-Requested-With": "XMLHttpRequest",
          Accept: "application/json",
          "X-CSRFToken": getCsrfToken(),
        },
        body: new FormData(form),
        credentials: "same-origin",
      });

      const data = await response.json().catch(() => null);
      if (!response.ok || !data || !data.ok) {
        throw new Error((data && data.detail) || "Не удалось поставить лайк");
      }

      button.classList.toggle("is-liked", Boolean(data.liked));
      if (countEl) countEl.textContent = String(data.likes_count);
      const icon = button.querySelector("svg");
      if (icon && data.liked) {
        icon.style.animation = "none";
        void icon.offsetWidth;
        icon.style.animation = "";
      }
    } catch (err) {
      console.error(err);
    } finally {
      button.disabled = false;
    }
  }

  function initLikes() {
    document.querySelectorAll("form.like-form").forEach((form) => {
      form.addEventListener("submit", (event) => {
        event.preventDefault();
        toggleLike(form);
      });
    });
  }

  function initReveal() {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add("is-visible");
            observer.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.12 }
    );
    document.querySelectorAll("[data-reveal]").forEach((el) => observer.observe(el));
  }

  function fileKey(file) {
    return `${file.name}::${file.size}::${file.lastModified}`;
  }

  function initComposerUploads() {
    document.querySelectorAll("[data-composer]").forEach((form) => {
      const input =
        form.querySelector("[data-file-input]") ||
        form.querySelector('input[type="file"][name="files"]');
      const preview = form.querySelector("[data-file-preview]");
      if (!input || !preview) return;


      let selected = [];

      const syncInput = () => {
        const dt = new DataTransfer();
        selected.forEach((file) => dt.items.add(file));
        input.files = dt.files;
      };

      const renderPreview = () => {
        preview.innerHTML = "";
        if (!selected.length) {
          preview.hidden = true;
          return;
        }
        preview.hidden = false;
        selected.forEach((file, index) => {
          const item = document.createElement("div");
          item.className = "file-preview-item";

          const removeBtn = document.createElement("button");
          removeBtn.type = "button";
          removeBtn.className = "file-preview-remove";
          removeBtn.setAttribute("aria-label", "Удалить файл");
          removeBtn.textContent = "×";
          removeBtn.addEventListener("click", (event) => {
            event.preventDefault();
            event.stopPropagation();
            selected.splice(index, 1);
            syncInput();
            renderPreview();
          });
          item.appendChild(removeBtn);

          if (file.type.startsWith("image/")) {
            const img = document.createElement("img");
            img.alt = file.name;
            img.src = URL.createObjectURL(file);
            item.appendChild(img);
          } else {
            const label = document.createElement("span");
            label.textContent = file.name;
            item.appendChild(label);
          }
          preview.appendChild(item);
        });
      };

      input.addEventListener("change", () => {
        const incoming = Array.from(input.files || []);
        if (!incoming.length) {

          syncInput();
          return;
        }
        const known = new Set(selected.map(fileKey));
        incoming.forEach((file) => {
          const key = fileKey(file);
          if (!known.has(key)) {
            selected.push(file);
            known.add(key);
          }
        });
        syncInput();
        renderPreview();
      });


      form.addEventListener("submit", () => {
        syncInput();
      });
    });
  }

  function initMediaCarousels() {
    document.querySelectorAll("[data-media-carousel]").forEach((root) => {
      const slides = Array.from(root.querySelectorAll("[data-carousel-slide]"));
      if (slides.length <= 1) return;

      let index = Math.max(
        0,
        slides.findIndex((slide) => slide.classList.contains("is-active"))
      );
      let animating = false;
      const counter = root.querySelector("[data-carousel-counter]");
      const dots = Array.from(root.querySelectorAll("[data-carousel-dot]"));
      const animClasses = [
        "is-active",
        "is-prep-from-left",
        "is-prep-from-right",
        "is-leave-to-left",
        "is-leave-to-right",
      ];

      const clearAnim = (slide) => {
        slide.classList.remove(...animClasses);
      };

      const show = (nextIndex, direction = 0) => {
        const target = (nextIndex + slides.length) % slides.length;
        if (target === index || animating) return;

        let dir = direction;
        if (!dir) {
          dir = target > index ? 1 : -1;
          if (index === slides.length - 1 && target === 0) dir = 1;
          if (index === 0 && target === slides.length - 1) dir = -1;
        }

        const outgoing = slides[index];
        const incoming = slides[target];
        animating = true;
        let settled = false;

        slides.forEach((slide) => {
          if (slide !== outgoing && slide !== incoming) clearAnim(slide);
        });

        clearAnim(outgoing);
        clearAnim(incoming);
        outgoing.classList.add(dir > 0 ? "is-leave-to-left" : "is-leave-to-right");
        incoming.classList.add(dir > 0 ? "is-prep-from-right" : "is-prep-from-left");

        requestAnimationFrame(() => {
          requestAnimationFrame(() => {
            incoming.classList.remove("is-prep-from-left", "is-prep-from-right");
            incoming.classList.add("is-active");
          });
        });

        const finish = (event) => {
          if (settled) return;
          if (event && event.target !== incoming) return;
          if (event && event.propertyName && event.propertyName !== "transform" && event.propertyName !== "opacity") {
            return;
          }
          settled = true;
          clearAnim(outgoing);
          incoming.classList.remove(
            "is-prep-from-left",
            "is-prep-from-right",
            "is-leave-to-left",
            "is-leave-to-right"
          );
          incoming.classList.add("is-active");
          animating = false;
        };
        incoming.addEventListener("transitionend", finish);
        window.setTimeout(() => finish(), 400);

        index = target;
        dots.forEach((dot, i) => {
          dot.classList.toggle("is-active", i === index);
        });
        if (counter) counter.textContent = `${index + 1} / ${slides.length}`;
      };

      root.querySelector("[data-carousel-prev]")?.addEventListener("click", (event) => {
        event.preventDefault();
        event.stopPropagation();
        show(index - 1, -1);
      });
      root.querySelector("[data-carousel-next]")?.addEventListener("click", (event) => {
        event.preventDefault();
        event.stopPropagation();
        show(index + 1, 1);
      });
      dots.forEach((dot) => {
        dot.addEventListener("click", (event) => {
          event.preventDefault();
          event.stopPropagation();
          show(Number(dot.getAttribute("data-carousel-dot") || 0));
        });
      });

      let touchX = null;
      root.addEventListener(
        "touchstart",
        (event) => {
          touchX = event.changedTouches[0].clientX;
        },
        { passive: true }
      );
      root.addEventListener(
        "touchend",
        (event) => {
          if (touchX == null) return;
          const dx = event.changedTouches[0].clientX - touchX;
          touchX = null;
          if (Math.abs(dx) < 40) return;
          if (dx < 0) show(index + 1, 1);
          else show(index - 1, -1);
        },
        { passive: true }
      );
    });
  }

  function initLightbox() {
    const overlay = document.createElement("div");
    overlay.className = "lightbox";
    overlay.setAttribute("role", "dialog");
    overlay.setAttribute("aria-modal", "true");
    overlay.innerHTML = `
      <button type="button" class="lightbox-close" data-lightbox-close aria-label="Закрыть">×</button>
      <button type="button" class="lightbox-nav lightbox-nav--prev" data-lightbox-prev aria-label="Предыдущее">‹</button>
      <div class="lightbox-inner"><img alt=""></div>
      <button type="button" class="lightbox-nav lightbox-nav--next" data-lightbox-next aria-label="Следующее">›</button>
      <div class="lightbox-counter" data-lightbox-counter hidden></div>
    `;
    document.body.appendChild(overlay);

    const img = overlay.querySelector("img");
    const counter = overlay.querySelector("[data-lightbox-counter]");
    const prevBtn = overlay.querySelector("[data-lightbox-prev]");
    const nextBtn = overlay.querySelector("[data-lightbox-next]");


    let gallery = [];
    let index = 0;

    const render = () => {
      if (!gallery.length) return;
      const item = gallery[index];
      img.src = item.src;
      img.alt = item.alt || "";
      if (gallery.length > 1) {
        counter.hidden = false;
        counter.textContent = `${index + 1} / ${gallery.length}`;
        prevBtn.style.display = "";
        nextBtn.style.display = "";
      } else {
        counter.hidden = true;
        prevBtn.style.display = "none";
        nextBtn.style.display = "none";
      }
    };

    const open = (items, startIndex = 0) => {
      gallery = items;
      index = startIndex;
      render();
      overlay.classList.add("is-open");
      document.body.style.overflow = "hidden";
    };

    const close = () => {
      overlay.classList.remove("is-open");
      document.body.style.overflow = "";
      img.removeAttribute("src");
      gallery = [];
    };

    const step = (delta) => {
      if (gallery.length <= 1) return;
      index = (index + delta + gallery.length) % gallery.length;
      render();
    };

    overlay.addEventListener("click", (event) => {
      if (event.target === overlay || event.target.closest("[data-lightbox-close]")) {
        close();
      }
    });
    prevBtn.addEventListener("click", (event) => {
      event.stopPropagation();
      step(-1);
    });
    nextBtn.addEventListener("click", (event) => {
      event.stopPropagation();
      step(1);
    });
    document.addEventListener("keydown", (event) => {
      if (!overlay.classList.contains("is-open")) return;
      if (event.key === "Escape") close();
      if (event.key === "ArrowLeft") step(-1);
      if (event.key === "ArrowRight") step(1);
    });

    document.addEventListener("click", (event) => {
      const trigger = event.target.closest("[data-lightbox-open]");
      if (!trigger) return;
      event.preventDefault();
      event.stopPropagation();

      const root =
        trigger.closest("[data-media-carousel]") ||
        trigger.closest(".post-media") ||
        trigger.parentElement;
      const buttons = root
        ? Array.from(root.querySelectorAll("[data-lightbox-open]"))
        : [trigger];
      const items = buttons.map((btn) => ({
        src: btn.getAttribute("data-lightbox-src") || "",
        alt: btn.getAttribute("data-lightbox-alt") || "",
      }));
      const start = Math.max(0, buttons.indexOf(trigger));
      open(items, start);
    });
  }

  function initReportPrompt() {
    let dialog = null;
    let activeForm = null;
    let previousOverflow = "";

    const ensureDialog = () => {
      if (dialog) return dialog;
      dialog = document.createElement("div");
      dialog.className = "report-modal";
      dialog.setAttribute("role", "dialog");
      dialog.setAttribute("aria-modal", "true");
      dialog.setAttribute("aria-labelledby", "report-modal-title");
      dialog.hidden = true;
      dialog.innerHTML = `
        <div class="report-modal-backdrop" data-report-cancel></div>
        <div class="report-modal-card">
          <h2 id="report-modal-title">Пожаловаться на пост</h2>
          <p class="muted">Кратко опишите причину — модератор увидит её в очереди жалоб.</p>
          <label class="report-modal-label" for="report-modal-reason">Причина</label>
          <textarea id="report-modal-reason" class="report-modal-reason" rows="4" maxlength="280" placeholder="Например: оскорбления, спам, недостоверная информация…"></textarea>
          <p class="report-modal-error" data-report-error hidden>Укажите причину жалобы</p>
          <div class="report-modal-actions">
            <button type="button" class="btn btn-ghost" data-report-cancel>Отмена</button>
            <button type="button" class="btn btn-accent" data-report-submit>Отправить</button>
          </div>
        </div>
      `;
      document.body.appendChild(dialog);

      const reason = dialog.querySelector(".report-modal-reason");
      const error = dialog.querySelector("[data-report-error]");

      const close = () => {
        dialog.hidden = true;
        dialog.classList.remove("is-open");
        document.body.style.overflow = previousOverflow;
        activeForm = null;
        reason.value = "";
        error.hidden = true;
      };

      dialog.querySelectorAll("[data-report-cancel]").forEach((el) => {
        el.addEventListener("click", () => {
          close();
          if (typeof window.hidePageLoader === "function") window.hidePageLoader();
        });
      });

      dialog.querySelector("[data-report-submit]").addEventListener("click", () => {
        const text = reason.value.trim();
        if (text.length < 3) {
          error.hidden = false;
          reason.focus();
          return;
        }
        if (!activeForm) return;
        const input = activeForm.querySelector('input[name="reason"]');
        if (input) input.value = text;
        const form = activeForm;
        close();
        form.dataset.reportReady = "1";
        if (typeof form.requestSubmit === "function") form.requestSubmit();
        else form.submit();
      });

      document.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && dialog.classList.contains("is-open")) {
          close();
          if (typeof window.hidePageLoader === "function") window.hidePageLoader();
        }
      });

      dialog._reason = reason;
      dialog._error = error;
      dialog._close = close;
      return dialog;
    };

    const open = (form) => {
      const modal = ensureDialog();
      activeForm = form;
      previousOverflow = document.body.style.overflow;
      document.body.style.overflow = "hidden";
      modal.hidden = false;
      modal.classList.add("is-open");
      modal._error.hidden = true;
      modal._reason.value = "";
      window.setTimeout(() => modal._reason.focus(), 20);
    };

    document.querySelectorAll("form[data-report-prompt]").forEach((form) => {
      form.addEventListener(
        "submit",
        (event) => {
          if (form.dataset.reportReady === "1") {
            form.dataset.reportReady = "0";
            return;
          }
          event.preventDefault();
          event.stopImmediatePropagation();
          open(form);
        },
        true
      );
    });
  }

  function initPageLoader() {
    const loader = document.getElementById("page-loader");
    if (!loader) return;

    let visible = false;
    let showTimer = 0;

    const show = (message) => {
      if (showTimer) window.clearTimeout(showTimer);
      showTimer = window.setTimeout(() => {
        loader.hidden = false;
        loader.setAttribute("aria-hidden", "false");
        const text = loader.querySelector(".page-loader__text");
        if (text) text.textContent = message || "Загрузка…";
        document.documentElement.classList.add("is-page-loading");
        visible = true;
      }, 120);
    };

    const hide = () => {
      if (showTimer) {
        window.clearTimeout(showTimer);
        showTimer = 0;
      }
      loader.hidden = true;
      loader.setAttribute("aria-hidden", "true");
      document.documentElement.classList.remove("is-page-loading");
      visible = false;
    };

    window.showPageLoader = show;
    window.hidePageLoader = hide;

    const shouldSkipLink = (anchor) => {
      if (!anchor || anchor.getAttribute("data-no-loader") !== null) return true;
      if (anchor.target && anchor.target !== "_self") return true;
      if (anchor.hasAttribute("download")) return true;
      const href = anchor.getAttribute("href");
      if (!href || href.startsWith("#") || href.startsWith("javascript:")) return true;
      try {
        const url = new URL(anchor.href, window.location.href);
        if (url.origin !== window.location.origin) return true;
        if (/\/download\/?$/i.test(url.pathname) || /\/download\//i.test(url.pathname)) {
          return true;
        }
        if (
          url.pathname === window.location.pathname &&
          url.search === window.location.search &&
          url.hash
        ) {
          return true;
        }
      } catch (err) {
        return true;
      }
      return false;
    };

    document.addEventListener("click", (event) => {
      if (event.defaultPrevented) return;
      if (event.button !== 0) return;
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      const anchor = event.target.closest("a[href]");
      if (!anchor || shouldSkipLink(anchor)) return;
      const custom = anchor.getAttribute("data-loading-text");
      show(custom || "Загрузка…");
    });

    document.addEventListener(
      "click",
      (event) => {
        if (!event.defaultPrevented) return;
        const anchor = event.target.closest("a[href]");
        if (anchor) hide();
      },
      true
    );

    document.addEventListener("submit", (event) => {
      if (event.defaultPrevented) {
        hide();
        return;
      }
      const form = event.target;
      if (!(form instanceof HTMLFormElement)) return;
      if (form.getAttribute("data-no-loader") !== null) return;
      if (form.classList.contains("like-form")) return;
      if (form.dataset.submitting === "blocked") return;
      if (form.hasAttribute("data-report-prompt") && form.dataset.reportReady !== "1") {
        return;
      }
      show(form.getAttribute("data-loading-text") || "Загрузка…");
    });

    window.addEventListener("pageshow", hide);
    window.addEventListener("pagehide", hide);
  }

  function initSubmitLock() {
    const shouldKeepLabel = (btn) =>
      btn.classList.contains("btn-like") ||
      btn.classList.contains("btn-delete-post") ||
      Boolean(btn.querySelector("svg"));

    const unlock = (form) => {
      form.querySelectorAll('[type="submit"]').forEach((btn) => {
        btn.disabled = false;
        btn.removeAttribute("aria-busy");
        if (btn.dataset.label && !shouldKeepLabel(btn)) {
          btn.textContent = btn.dataset.label;
        }
      });
      form.dataset.submitting = "";
    };

    const lockForm = (form, submitter) => {
      form.dataset.submitting = "1";
      form.querySelectorAll('[type="submit"]').forEach((btn) => {
        if (!btn.dataset.label) btn.dataset.label = btn.textContent.trim();
        btn.disabled = true;
        btn.setAttribute("aria-busy", "true");
        if (shouldKeepLabel(btn)) return;
        if (!submitter || btn === submitter) {
          btn.textContent = "Подождите…";
        }
      });
    };

    document.querySelectorAll('form[method="post"]').forEach((form) => {
      if (form.getAttribute("data-submit-lock") === "off") return;

      if (form.classList.contains("like-form")) return;

      form.addEventListener("submit", (event) => {
        if (form.dataset.submitting === "1") {
          form.dataset.submitting = "blocked";
          event.preventDefault();
          if (typeof window.hidePageLoader === "function") window.hidePageLoader();
          return;
        }

        const confirmMsg = form.getAttribute("data-confirm");
        if (confirmMsg && !window.confirm(confirmMsg)) {
          event.preventDefault();
          unlock(form);
          if (typeof window.hidePageLoader === "function") window.hidePageLoader();
          return;
        }

        lockForm(form, event.submitter || null);
        if (typeof window.showPageLoader === "function") {
          window.showPageLoader(form.getAttribute("data-loading-text") || "Загрузка…");
        }
      });
    });

    window.addEventListener("pageshow", (event) => {
      if (!event.persisted) return;
      document.querySelectorAll('form[method="post"]').forEach(unlock);
      if (typeof window.hidePageLoader === "function") window.hidePageLoader();
    });
  }

  function initPresence() {
    const meta = document.querySelector('meta[name="presence-url"]');
    if (!meta) return;
    const url = meta.content;
    let lastSent = 0;
    const ping = () => {
      const now = Date.now();
      if (now - lastSent < 45000) return;
      lastSent = now;
      fetch(url, {
        method: "POST",
        headers: { "X-CSRFToken": getCsrfToken() },
        credentials: "same-origin",
      }).catch(() => {});
    };
    ["pointerdown", "keydown", "scroll", "touchstart"].forEach((ev) => {
      window.addEventListener(ev, ping, { passive: true });
    });
    ping();
  }

  function initJwtRefresh() {
    const meta = document.querySelector('meta[name="jwt-refresh-url"]');
    if (!meta) return;
    const url = meta.content;
    const refresh = () => {
      fetch(url, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCsrfToken(),
        },
        credentials: "same-origin",
        body: "{}",
      }).catch(() => {});
    };
    refresh();
    window.setInterval(refresh, 12 * 60 * 1000);
  }

  initTheme();
  initLikes();
  initReveal();
  initComposerUploads();
  initMediaCarousels();
  initLightbox();
  initReportPrompt();
  initPageLoader();
  initSubmitLock();
  initPresence();
  initJwtRefresh();
})();
