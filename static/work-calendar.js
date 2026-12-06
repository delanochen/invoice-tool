(() => {
  "use strict";
  const root = document.querySelector("[data-calendar-root]");
  if (!root) return;
  const months = root.querySelector("[data-calendar-months]");
  const host = document.getElementById("calendarDayDetail");
  const detailBody = host ? host.querySelector(".calendar-day-detail-body") : null;
  const detailDate = host ? host.querySelector(".calendar-day-detail-date") : null;
  const detailCount = host ? host.querySelector(".calendar-day-detail-count") : null;
  const collapseButton = host ? host.querySelector("[data-calendar-collapse]") : null;
  const scroller = root.closest(".erp-calendar-scroll");
  const storageKey = "workCalendarExpandedDay";
  const locale = document.documentElement.lang || "en";
  const participant = (root.dataset.participant || "").trim();
  const monthUrl = "/service-orders/calendar/month";

  const formatDay = (iso) => {
    const parts = iso.split("-").map(Number);
    const value = new Date(Date.UTC(parts[0], parts[1] - 1, parts[2]));
    try {
      return new Intl.DateTimeFormat(locale, {
        month: "long",
        day: "numeric",
        weekday: "long",
        timeZone: "UTC",
      }).format(value);
    } catch (error) {
      return iso;
    }
  };

  const detailFor = (iso, scope) => (scope || months).querySelector('[data-day-detail="' + iso + '"]');

  const openDay = (iso, scope) => {
    const detail = detailFor(iso, scope);
    if (!detail || !host || !detailBody) return;
    const list = detail.querySelector(".calendar-day-list");
    if (!list) return;
    detailBody.replaceChildren(list.cloneNode(true));
    const daysTemplate = host.dataset.daysTemplate || "{n}/{m}";
    const daysText = window.uiTranslate ? window.uiTranslate(daysTemplate) : daysTemplate;
    detailBody.querySelectorAll("[data-days]").forEach((node) => {
      const parts = node.dataset.days.split("/");
      node.textContent = daysText.replace("{n}", parts[0]).replace("{m}", parts[1]);
    });
    if (detailDate) detailDate.textContent = formatDay(iso);
    if (detailCount) detailCount.textContent = String(list.querySelectorAll(".calendar-day-item").length);
    host.hidden = false;
    host.dataset.day = iso;
    try {
      localStorage.setItem(storageKey, iso);
    } catch (error) {
      /* storage may be unavailable */
    }
    host.scrollIntoView({ block: "nearest" });
  };

  const closeDay = () => {
    if (!host) return;
    host.hidden = true;
    delete host.dataset.day;
    if (detailBody) detailBody.replaceChildren();
    try {
      localStorage.removeItem(storageKey);
    } catch (error) {
      /* storage may be unavailable */
    }
  };

  root.addEventListener("click", (event) => {
    if (event.target.closest("a")) return;
    const cell = event.target.closest("[data-calendar-day]");
    if (!cell) return;
    openDay(cell.dataset.calendarDay, cell.closest("[data-calendar-month]"));
  });

  root.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" && event.key !== " ") return;
    const cell = event.target.closest("[data-calendar-day]");
    if (!cell) return;
    event.preventDefault();
    openDay(cell.dataset.calendarDay, cell.closest("[data-calendar-month]"));
  });

  if (collapseButton) collapseButton.addEventListener("click", closeDay);

  try {
    const stored = localStorage.getItem(storageKey);
    if (stored && detailFor(stored)) openDay(stored);
  } catch (error) {
    /* storage may be unavailable */
  }

  const sections = () => Array.from(months.querySelectorAll("[data-calendar-month]"));
  const loading = { prev: false, next: false };
  const finished = { prev: false, next: false };

  const monthUrlFor = (year, month) => {
    const params = new URLSearchParams({ year: String(year), month: String(month) });
    if (participant) params.set("participant", participant);
    return monthUrl + "?" + params.toString();
  };

  const boundary = (direction) => {
    const list = sections();
    if (!list.length) return null;
    const section = direction === "next" ? list[list.length - 1] : list[0];
    let year = Number(section.dataset.year);
    let month = Number(section.dataset.month);
    if (direction === "next") {
      month += 1;
      if (month > 12) {
        month = 1;
        year += 1;
      }
    } else {
      month -= 1;
      if (month < 1) {
        month = 12;
        year -= 1;
      }
    }
    return { year: year, month: month };
  };

  const loadMonth = async (direction) => {
    if (loading[direction] || finished[direction]) return;
    const target = boundary(direction);
    if (!target) return;
    loading[direction] = true;
    try {
      const response = await fetch(monthUrlFor(target.year, target.month), {
        headers: { "X-Requested-With": "fetch" },
      });
      if (!response.ok) {
        finished[direction] = true;
        return;
      }
      const html = (await response.text()).trim();
      if (!html) {
        finished[direction] = true;
        return;
      }
      const template = document.createElement("template");
      template.innerHTML = html;
      const section = template.content.querySelector("[data-calendar-month]");
      if (!section) {
        finished[direction] = true;
        return;
      }
      const beforeHeight = root.scrollHeight;
      if (direction === "next") {
        months.append(section);
      } else {
        months.prepend(section);
        const added = root.scrollHeight - beforeHeight;
        if (scroller && scroller.scrollHeight > scroller.clientHeight) {
          scroller.scrollTop += added;
        } else {
          window.scrollBy(0, added);
        }
      }
      if (Number(section.dataset.eventCount) === 0) finished[direction] = true;
    } catch (error) {
      /* leave the direction open so a later scroll can retry */
    } finally {
      loading[direction] = false;
    }
  };

  if ("IntersectionObserver" in window) {
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (!entry.isIntersecting) continue;
          loadMonth(entry.target.dataset.calendarSentinel);
        }
      },
      { rootMargin: "240px 0px" }
    );
    root.querySelectorAll("[data-calendar-sentinel]").forEach((sentinel) => observer.observe(sentinel));
  }
})();
