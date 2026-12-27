// `DESIGN.md`'s frontmatter colours and control sizes, copied by hand: the browser tests compare
// the rendered page with these, not with `src/index.css`.

export const colors = {
  light: {
    background: "#f7f8fa",
    surface: "#ffffff",
    "surface-2": "#f1f3f5",
    border: "#e3e6ea",
    "border-strong": "#cfd4da",
    foreground: "#16181d",
    "muted-foreground": "#5f6672",
    primary: "#16181d",
    "primary-foreground": "#ffffff",
    warning: "#8a6100",
    "warning-bg": "#fff6dc",
    error: "#b42318",
    "error-bg": "#fdecea",
    profit: "#0b7285",
    loss: "#c92a2a",
  },
  dark: {
    background: "#0b0c0e",
    surface: "#111316",
    "surface-2": "#181b1f",
    border: "#24282e",
    "border-strong": "#333941",
    foreground: "#e6e8eb",
    "muted-foreground": "#9aa1ab",
    primary: "#e6e8eb",
    "primary-foreground": "#111316",
    warning: "#e0b341",
    "warning-bg": "#2a2310",
    error: "#f97066",
    "error-bg": "#2c1513",
    profit: "#3bc9db",
    loss: "#ff6b6b",
  },
};

export const sizes = {
  controlDesktop: 32,
  controlPhone: 44,
  radius: "4px",
  sidebar: 260,
  threadMax: 720,
};

/** The colours of one theme, as `getComputedStyle` writes them (`rgb(r, g, b)`). */
export function theme(dark: boolean): Record<keyof (typeof colors)["light"], string> {
  const hex = dark ? colors.dark : colors.light;
  return Object.fromEntries(
    Object.entries(hex).map(([name, value]) => {
      const n = Number.parseInt(value.slice(1), 16);
      return [name, `rgb(${n >> 16}, ${(n >> 8) & 255}, ${n & 255})`];
    }),
  ) as Record<keyof (typeof colors)["light"], string>;
}
