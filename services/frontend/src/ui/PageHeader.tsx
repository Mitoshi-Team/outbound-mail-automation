type Props = {
  title: string;
  notice?: string;
};

export function PageHeader({ title, notice }: Props) {
  return (
    <header className="ui-page-header">
      <h1 className="ui-page-header__title">{title}</h1>
      {notice && <span className="ui-page-header__notice">{notice}</span>}
    </header>
  );
}
