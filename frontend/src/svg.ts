// Мини-хелперы для SVG без зависимостей.

const NS = "http://www.w3.org/2000/svg";

export function el<K extends keyof SVGElementTagNameMap>(
  tag: K,
  attrs: Record<string, string | number> = {},
  parent?: Element,
): SVGElementTagNameMap[K] {
  const node = document.createElementNS(NS, tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, String(value));
  parent?.appendChild(node);
  return node;
}

export function text(content: string, attrs: Record<string, string | number>, parent: Element): SVGTextElement {
  const node = el("text", attrs, parent);
  node.textContent = content;
  return node;
}

/** Столбец с округлённым верхом (4 px) и прямым основанием — данные растут от базовой линии. */
export function columnPath(x: number, y: number, width: number, height: number, radius = 4): string {
  const r = Math.min(radius, width / 2, height);
  if (height <= 0) return "";
  return [
    `M${x},${y + height}`,
    `V${y + r}`,
    `Q${x},${y} ${x + r},${y}`,
    `H${x + width - r}`,
    `Q${x + width},${y} ${x + width},${y + r}`,
    `V${y + height}`,
    "Z",
  ].join("");
}

/** «Красивый» верх оси: 0–50–100–150… */
export function niceMax(value: number): { max: number; step: number } {
  const target = Math.max(value, 10);
  const raw = target / 4;
  const magnitude = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * magnitude).find((s) => s >= raw) ?? 10 * magnitude;
  return { max: Math.ceil(target / step) * step, step };
}
