import { type Page } from "@playwright/test";

// Dependency-free page checks shared by the accessibility specs. They support an engineering goal of WCAG 2.2 AA; they are not a certification.
/** In-page audit of what is rendered now. Returns a list of plain-language problems. */
export async function audit(page: Page): Promise<string[]> {
  await page.waitForTimeout(700); // let entrance animations finish, so colours are measured at rest
  return page.evaluate(() => {
    const problems: string[] = [];
    const visible = (el: Element) => {
      if (el.closest('[aria-hidden="true"], [hidden], [inert], .sr-only, .skip-link')) return false;
      const s = getComputedStyle(el);
      const r = el.getBoundingClientRect();
      return s.visibility !== "hidden" && s.display !== "none" && r.width > 1 && r.height > 1;
    };
    const describe = (el: Element) => `<${el.tagName.toLowerCase()}${el.getAttribute("data-testid") ? ` data-testid=${el.getAttribute("data-testid")}` : ""}> "${(el.textContent ?? "").trim().slice(0, 40)}"`;
    // 1. every control has a name
    for (const el of document.querySelectorAll('a[href], button, input:not([type=hidden]), select, textarea, [role="tab"], summary')) {
      if (!visible(el)) continue;
      const labelled = el.getAttribute("aria-labelledby")?.split(/\s+/).map((i) => document.getElementById(i)?.textContent ?? "").join("");
      const name = [el.getAttribute("aria-label"), labelled, ...[...((el as HTMLInputElement).labels ?? [])].map((l) => l.textContent), ["INPUT", "SELECT", "TEXTAREA"].includes(el.tagName) ? "" : el.textContent, el.querySelector("img")?.getAttribute("alt"), el.getAttribute("title")].find((x) => x && x.trim());
      if (!name) problems.push(`no accessible name: ${describe(el)}`);
    }
    // 2. ids are unique, references resolve, images have alternatives
    const ids = [...document.querySelectorAll("[id]")].map((e) => e.id);
    for (const d of new Set(ids.filter((x, i) => ids.indexOf(x) !== i))) problems.push(`duplicate id: ${d}`);
    for (const el of document.querySelectorAll("[aria-describedby], [aria-labelledby]")) {
      if (!visible(el)) continue;
      for (const attr of ["aria-describedby", "aria-labelledby"]) for (const i of el.getAttribute(attr)?.split(/\s+/) ?? []) if (i && !document.getElementById(i)) problems.push(`${attr} points nowhere (${i}): ${describe(el)}`);
    }
    for (const img of document.querySelectorAll("img")) if (visible(img) && !img.hasAttribute("alt")) problems.push("image without alt");
    // 3. one page heading
    const h1 = [...document.querySelectorAll("h1")].filter(visible);
    const dialog = document.querySelector('[role="dialog"]');
    if (dialog) {
      // the page behind an open dialog is inert, so what must be there is the dialog's own name
      if (!dialog.getAttribute("aria-label") && !dialog.getAttribute("aria-labelledby")) problems.push("dialog without a name");
    } else if (h1.length !== 1) problems.push(`expected one h1, found ${h1.length}`);
    if (!document.querySelector("main")) problems.push("no main landmark");
    // headings never skip a level on the way down (a dialog starts its own outline)
    const scope = dialog ?? document.querySelector("main");
    let level = dialog ? 1 : 0;
    for (const h of scope?.querySelectorAll("h1, h2, h3, h4, h5, h6") ?? []) {
      if (!visible(h)) continue;
      const n = Number(h.tagName[1]);
      if (n > level + 1) problems.push(`heading level jumps from ${level} to ${n}: ${describe(h)}`);
      level = n;
    }
    // 4. text contrast (4.5:1, or 3:1 for large text), compositing translucent layers on a canvas so any CSS colour syntax is understood
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 1;
    const ctx = canvas.getContext("2d", { willReadFrequently: true })!;
    const paint = (colours: string[]) => {
      ctx.globalAlpha = 1;
      ctx.fillStyle = "#ffffff";
      ctx.fillRect(0, 0, 1, 1);
      for (const c of colours) {
        ctx.fillStyle = c;
        ctx.fillRect(0, 0, 1, 1);
      }
      return [...ctx.getImageData(0, 0, 1, 1).data].slice(0, 3);
    };
    const lum = (rgb: number[]) => {
      const [r, g, b] = rgb.map((v) => {
        const x = v / 255;
        return x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4;
      });
      return 0.2126 * r + 0.7152 * g + 0.0722 * b;
    };
    const seen = new Set<string>();
    for (const el of document.querySelectorAll("body *")) {
      const direct = [...el.childNodes].some((n) => n.nodeType === 3 && (n.textContent ?? "").trim().length > 1);
      if (!direct || !visible(el) || el.closest(":disabled, [aria-disabled='true'], option, svg")) continue;
      const chain: Element[] = [];
      let onImage = false;
      let opacity = 1;
      for (let n: Element | null = el; n; n = n.parentElement) {
        chain.unshift(n);
        const s = getComputedStyle(n);
        if (s.backgroundImage !== "none") onImage = true;
        opacity *= Number(s.opacity);
      }
      if (onImage || opacity < 0.99) continue;
      const backgrounds = chain.map((n) => getComputedStyle(n).backgroundColor);
      const s = getComputedStyle(el);
      const bg = paint(backgrounds);
      const fg = paint([...backgrounds, s.color]);
      const [a, b] = [lum(fg), lum(bg)].sort((x, y) => y - x);
      const ratio = (a + 0.05) / (b + 0.05);
      const size = parseFloat(s.fontSize);
      const need = size >= 24 || (size >= 18.66 && Number(s.fontWeight) >= 700) ? 3 : 4.5;
      const key = `${s.color}|${backgrounds.at(-1)}|${need}`;
      if (ratio < need - 0.05 && !seen.has(key)) {
        seen.add(key);
        problems.push(`contrast ${ratio.toFixed(2)} < ${need}: ${describe(el)}`);
      }
    }
    // 5. targets are at least 24 by 24 CSS pixels (links inside a sentence are exempt)
    for (const el of document.querySelectorAll('button, select, [role="tab"], input[type=checkbox], input[type=radio]')) {
      if (!visible(el)) continue;
      const box = (el.matches("input") ? el.closest("label") ?? el : el).getBoundingClientRect();
      if (box.width < 23.5 || box.height < 23.5) problems.push(`target smaller than 24px: ${describe(el)}`);
    }
    return problems;
  });
}

/** No sideways scrolling (reflow): 320 CSS px is a 1280px window at 400% zoom; 640 is 200%. */
export async function reflow(page: Page, where: string): Promise<string[]> {
  const out: string[] = [];
  for (const width of [640, 320]) {
    await page.setViewportSize({ width, height: 720 });
    await page.waitForTimeout(250);
    const extra = await page.evaluate(() => {
      const over = document.documentElement.scrollWidth - window.innerWidth;
      if (over <= 1) return null;
      const culprit = [...document.querySelectorAll("body *")].find((e) => e.getBoundingClientRect().right > window.innerWidth + 1 && !e.closest('[aria-hidden="true"]'));
      return `${over}px (${culprit?.tagName.toLowerCase()} ${culprit?.getAttribute("data-testid") ?? culprit?.textContent?.trim().slice(0, 40)})`;
    });
    if (extra) out.push(`${where} scrolls sideways at ${width}px by ${extra}`);
  }
  await page.setViewportSize({ width: 1280, height: 720 });
  return out;
}
