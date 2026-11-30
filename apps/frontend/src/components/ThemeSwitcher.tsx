import { THEMES, type ThemeId } from "../theme";

export function ThemeSwitcher({ theme, onChange }: { theme: ThemeId; onChange: (theme: ThemeId) => void }) {
  return (
    <div className="theme-switcher" role="group" aria-label="Tema da interface">
      {THEMES.map((option) => (
        <button
          key={option.id}
          type="button"
          className="theme-option"
          aria-pressed={theme === option.id}
          onClick={() => onChange(option.id)}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}
