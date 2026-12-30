/** A reading page inside the app: contents on the left, text beside it. */
export function Doc({ title, contents, children }: { title: string; contents: readonly (readonly [string, string])[]; children: React.ReactNode }) {
  return (
    <div className="page doc">
      <nav aria-label="On this page">
        <p>On this page</p>
        <ul>
          {contents.map(([id, name]) => (
            <li key={id}>
              <a href={`#${id}`}>{name}</a>
            </li>
          ))}
        </ul>
      </nav>
      <div className="text">
        <h1>{title}</h1>
        {children}
      </div>
    </div>
  );
}
