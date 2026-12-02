import { THEMES, type ThemeId } from "../theme";
import { Icon, type IconName } from "./Icon";

const THEME_ICON: Record<ThemeId, IconName> = { light: "sun", dark: "moon", contrast: "contrast" };

export function ThemeSwitcher({ theme, onChange }: { theme: ThemeId; onChange: (theme: ThemeId) => void }) {
  return (
    <div className="theme-switcher" role="group" aria-label="Tema da interface">
      {THEMES.map((option) => (
        <button
          key={option.id}
          type="button"
          className="theme-option"
          aria-pressed={theme === option.id}
          title={option.label}
          onClick={() => onChange(option.id)}
        >
          <Icon name={THEME_ICON[option.id]} size={16} />
          <span className="theme-label">{option.label}</span>
        </button>
      ))}
    </div>
  );
}