/*
 * Sowcrates interaction layer.
 *
 * Bootstrap's JavaScript is gone, so this file supplies the handful of
 * behaviours the templates rely on: the sticky header state, the mobile
 * sidebar drawer, modals, dropdowns, tabs, flash toasts, reveal-on-scroll,
 * counters, password toggles and the scroll-snap gallery.
 *
 * Everything is optional and guarded by null checks, which keeps the file safe
 * on pages that only use a few of the features.
 */

(function () {
  "use strict";

  const SELECTOR_FOCUSABLE =
    'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

  function lockBody(locked) {
    document.body.classList.toggle("is-locked", locked);
  }

  function anyOverlayOpen() {
    return Boolean(
      document.querySelector(".modal.is-open") ||
        document.querySelector(".mobile-menu.is-open") ||
        document.querySelector(".app-sidebar.is-open"),
    );
  }

  /* ----------------------------------------------------------------- header */
  const header = document.querySelector("[data-site-header]");
  if (header) {
    const syncHeader = () => {
      header.classList.toggle("is-scrolled", window.scrollY > 8);
    };
    syncHeader();
    window.addEventListener("scroll", syncHeader, { passive: true });
  }

  /* ---------------------------------------------------------- public menu */
  const mobileMenu = document.querySelector("[data-menu]");
  if (mobileMenu) {
    const openMenu = document.querySelector("[data-menu-open]");
    const closeButtons = mobileMenu.querySelectorAll("[data-menu-close]");

    const setMenu = (open) => {
      mobileMenu.classList.toggle("is-open", open);
      mobileMenu.setAttribute("aria-hidden", String(!open));
      lockBody(open || anyOverlayOpen());
    };

    if (openMenu) {
      openMenu.addEventListener("click", () => setMenu(true));
    }

    closeButtons.forEach((button) => {
      button.addEventListener("click", () => setMenu(false));
    });

    mobileMenu.querySelectorAll("a").forEach((link) => {
      link.addEventListener("click", () => setMenu(false));
    });

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && mobileMenu.classList.contains("is-open")) {
        setMenu(false);
      }
    });
  }

  /* ------------------------------------------------------- sidebar drawer */
  const sidebar = document.querySelector("[data-drawer]");
  const drawerBackdrop = document.querySelector("[data-drawer-backdrop]");

  if (sidebar) {
    const toggles = document.querySelectorAll("[data-drawer-toggle]");
    const closeButtons = sidebar.querySelectorAll("[data-drawer-close]");

    const setDrawer = (open) => {
      sidebar.classList.toggle("is-open", open);
      if (drawerBackdrop) {
        drawerBackdrop.classList.toggle("is-open", open);
      }
      lockBody(open || anyOverlayOpen());
    };

    toggles.forEach((button) => {
      button.addEventListener("click", () => setDrawer(true));
    });

    closeButtons.forEach((button) => {
      button.addEventListener("click", () => setDrawer(false));
    });

    if (drawerBackdrop) {
      drawerBackdrop.addEventListener("click", () => setDrawer(false));
    }

    sidebar.querySelectorAll("a").forEach((link) => {
      link.addEventListener("click", () => setDrawer(false));
    });

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && sidebar.classList.contains("is-open")) {
        setDrawer(false);
      }
    });
  }

  /* ---------------------------------------------------------------- modals */
  let lastFocused = null;

  function openModal(modal) {
    if (!modal) {
      return;
    }
    lastFocused = document.activeElement;
    modal.classList.add("is-open");
    modal.setAttribute("aria-hidden", "false");
    lockBody(true);

    const dialog = modal.querySelector(".modal__dialog") || modal;
    const focusTarget = dialog.querySelector(SELECTOR_FOCUSABLE);
    if (focusTarget) {
      window.setTimeout(() => focusTarget.focus(), 50);
    }
  }

  function closeModal(modal) {
    if (!modal) {
      return;
    }
    modal.classList.remove("is-open");
    modal.setAttribute("aria-hidden", "true");
    lockBody(anyOverlayOpen());

    if (lastFocused && typeof lastFocused.focus === "function") {
      lastFocused.focus();
    }
    lastFocused = null;
  }

  document.querySelectorAll("[data-modal-open]").forEach((trigger) => {
    trigger.addEventListener("click", (event) => {
      event.preventDefault();
      const target = trigger.getAttribute("data-modal-open");
      openModal(document.querySelector(target));
    });
  });

  document.querySelectorAll(".modal").forEach((modal) => {
    modal.querySelectorAll("[data-modal-close]").forEach((button) => {
      button.addEventListener("click", () => closeModal(modal));
    });
  });

  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") {
      return;
    }
    const open = document.querySelector(".modal.is-open");
    if (open) {
      closeModal(open);
    }
  });

  /* ------------------------------------------------------------- dropdowns */
  document.querySelectorAll("[data-dropdown]").forEach((dropdown) => {
    const toggle = dropdown.querySelector("[data-dropdown-toggle]");
    if (!toggle) {
      return;
    }

    toggle.addEventListener("click", (event) => {
      event.preventDefault();
      const isOpen = dropdown.classList.toggle("is-open");
      toggle.setAttribute("aria-expanded", String(isOpen));
    });
  });

  document.addEventListener("click", (event) => {
    document.querySelectorAll("[data-dropdown].is-open").forEach((dropdown) => {
      if (!dropdown.contains(event.target)) {
        dropdown.classList.remove("is-open");
        const toggle = dropdown.querySelector("[data-dropdown-toggle]");
        if (toggle) {
          toggle.setAttribute("aria-expanded", "false");
        }
      }
    });
  });

  /* ------------------------------------------------------------------ tabs */
  document.querySelectorAll("[data-tabs]").forEach((group) => {
    const tabs = group.querySelectorAll("[data-tab-target]");

    tabs.forEach((tab) => {
      tab.addEventListener("click", () => {
        const targetSelector = tab.getAttribute("data-tab-target");
        const pane = document.querySelector(targetSelector);
        if (!pane) {
          return;
        }

        tabs.forEach((other) => {
          const isCurrent = other === tab;
          other.classList.toggle("is-active", isCurrent);
          other.setAttribute("aria-selected", String(isCurrent));
        });

        const scope =
          group.closest("[data-tabs-scope]") || group.parentElement || document;
        scope.querySelectorAll("[data-tab-pane]").forEach((otherPane) => {
          otherPane.hidden = otherPane !== pane;
        });

        document.dispatchEvent(
          new CustomEvent("sow:tab-change", {
            detail: { pane: pane, tab: tab },
          }),
        );
      });
    });
  });

  /* ----------------------------------------------------------- flash toasts */
  const flashStack = document.querySelector(".flash-stack");
  if (flashStack) {
    const dismiss = (flash) => {
      flash.classList.add("is-leaving");
      window.setTimeout(() => flash.remove(), 320);
    };

    flashStack.querySelectorAll("[data-flash]").forEach((flash) => {
      const close = flash.querySelector("[data-flash-dismiss]");
      if (close) {
        close.addEventListener("click", () => dismiss(flash));
      }
      window.setTimeout(() => dismiss(flash), 5500);
    });
  }

  /* --------------------------------------------------------- reveal / count */
  const revealTargets = document.querySelectorAll("[data-reveal]");
  if (revealTargets.length) {
    if ("IntersectionObserver" in window) {
      const observer = new IntersectionObserver(
        (entries) => {
          entries.forEach((entry) => {
            if (entry.isIntersecting) {
              entry.target.classList.add("is-revealed");
              observer.unobserve(entry.target);
            }
          });
        },
        { threshold: 0.14, rootMargin: "0px 0px -40px 0px" },
      );
      revealTargets.forEach((target) => observer.observe(target));
    } else {
      revealTargets.forEach((target) => target.classList.add("is-revealed"));
    }
  }

  const counters = document.querySelectorAll("[data-counter]");
  if (counters.length && "IntersectionObserver" in window) {
    const counterObserver = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (!entry.isIntersecting) {
            return;
          }

          const element = entry.target;
          const target = Number(element.getAttribute("data-counter"));
          const prefix = element.getAttribute("data-counter-prefix") || "";
          const suffix = element.getAttribute("data-counter-suffix") || "";
          const start = performance.now();
          const duration = 1200;

          const tick = (now) => {
            const progress = Math.min((now - start) / duration, 1);
            const eased = 1 - Math.pow(1 - progress, 3);
            element.textContent = prefix + Math.round(target * eased) + suffix;
            if (progress < 1) {
              window.requestAnimationFrame(tick);
            }
          };

          window.requestAnimationFrame(tick);
          counterObserver.unobserve(element);
        });
      },
      { threshold: 0.4 },
    );
    counters.forEach((counter) => counterObserver.observe(counter));
  }

  /* ------------------------------------------------------ password toggles */
  document.querySelectorAll("[data-password-toggle]").forEach((toggle) => {
    const field = toggle.closest(".password-field");
    const input = field ? field.querySelector("input") : null;
    if (!input) {
      return;
    }

    toggle.addEventListener("click", () => {
      const showing = input.type === "text";
      input.type = showing ? "password" : "text";
      toggle.setAttribute("aria-label", showing ? "Show password" : "Hide password");
      const eye = toggle.querySelector("[data-eye-show]");
      const eyeOff = toggle.querySelector("[data-eye-hide]");
      if (eye) {
        eye.hidden = !showing;
      }
      if (eyeOff) {
        eyeOff.hidden = showing;
      }
    });
  });

  /* --------------------------------------------------------------- gallery */
  document.querySelectorAll("[data-gallery]").forEach((gallery) => {
    const track = gallery.querySelector("[data-gallery-track]");
    const index = gallery.querySelector("[data-gallery-index]");
    const previous = gallery.querySelector("[data-gallery-prev]");
    const next = gallery.querySelector("[data-gallery-next]");
    if (!track) {
      return;
    }

    const slides = track.querySelectorAll("[data-gallery-slide]");
    const total = slides.length || 1;

    const update = () => {
      const width = track.clientWidth || 1;
      const current = Math.round(track.scrollLeft / width) + 1;
      if (index) {
        index.textContent = "Showing " + Math.min(current, total) + " of " + total;
      }
    };

    const scrollToSlide = (offset) => {
      track.scrollBy({ left: track.clientWidth * offset, behavior: "smooth" });
    };

    if (previous) {
      previous.addEventListener("click", () => scrollToSlide(-1));
    }
    if (next) {
      next.addEventListener("click", () => scrollToSlide(1));
    }

    track.addEventListener("scroll", update, { passive: true });
    update();
  });

  /* ------------------------------------------------------ chart resize hook */
  document.addEventListener("sow:tab-change", () => {
    if (typeof window.Chart === "undefined") {
      return;
    }
    if (typeof window.sowResizeCharts === "function") {
      window.sowResizeCharts();
    }
  });
})();
