import { Icon, type IconName } from "../components/Icon";

interface PageHeaderProps {
  icon: IconName;
  title: string;
  description: string;
}

export function PageHeader({ icon, title, description }: PageHeaderProps) {
  return (
    <div className="page-header">
      <span className="page-header-icon"><Icon name={icon} size={26} /></span>
      <div>
        <h1 tabIndex={-1}>{title}</h1>
        <p className="page-header-text">{description}</p>
      </div>
    </div>
  );
}