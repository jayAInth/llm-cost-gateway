import Link from "next/link";

export default function NotFound() {
  return (
    <div className="page">
      <div className="empty">
        <h1>This page does not exist</h1>
        <Link href="/" className="button main">
          Compare a task
        </Link>
      </div>
    </div>
  );
}
