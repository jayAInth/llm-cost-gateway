"use client";
import { ArrowDown, ArrowUp, ChevronsUpDown } from "lucide-react";
import { type ReactNode, useState } from "react";

export type ColumnDef<R> = {
  id: string;
  label: string;
  number?: boolean;
  /** What to sort by. Unknown values always go last. */
  sort?: (r: R) => string | number | undefined;
  cell: (r: R) => ReactNode;
};
export type Sort = { id: string; down: boolean };

export function sorted<R>(rows: R[], columns: ColumnDef<R>[], { id, down }: Sort): R[] {
  const by = columns.find((c) => c.id === id)?.sort;
  if (!by) return rows;
  return rows.toSorted((a, b) => {
    const [x, y] = [by(a), by(b)];
    if (x === undefined || y === undefined) return x === y ? 0 : x === undefined ? 1 : -1;
    const n = typeof x === "string" ? x.localeCompare(String(y)) : x - (y as number);
    return down ? -n : n;
  });
}

type Props<R> = { label: string; rows: R[]; columns: ColumnDef<R>[]; start: Sort; onSort?: (s: Sort) => void; rowKey: (r: R) => string; onOpen?: (r: R) => void; empty?: ReactNode };

/** A dense table. Every heading sorts. On a phone each row becomes a block and a menu does the sorting. */
export function DataTable<R>({ label, rows, columns, start, onSort, rowKey, onOpen, empty }: Props<R>) {
  const [sort, set] = useState(start);
  const setSort = (s: Sort) => {
    set(s);
    onSort?.(s);
  };
  const sortable = columns.filter((c) => c.sort);
  if (!rows.length) return <div className="empty">{empty}</div>;
  return (
    <>
      <div className="phone-sort">
        <label>
          Sort by{" "}
          <select value={sort.id} onChange={(e) => setSort({ id: e.target.value, down: Boolean(columns.find((c) => c.id === e.target.value)?.number) })}>
            {!start.id && <option value="">Newest first</option>}
            {sortable.map((c) => (
              <option key={c.id} value={c.id}>
                {c.label}
              </option>
            ))}
          </select>
        </label>
        {sort.id && (
          <button type="button" className="button" onClick={() => setSort({ ...sort, down: !sort.down })}>
            {sort.down ? <ArrowDown size={16} /> : <ArrowUp size={16} />} {sort.down ? "Descending" : "Ascending"}
          </button>
        )}
      </div>
      <div className="table-scroll">
        <table className="data" aria-label={label}>
          <thead>
            <tr>
              {columns.map((c) => {
                const on = sort.id === c.id;
                const Icon = !on ? ChevronsUpDown : sort.down ? ArrowDown : ArrowUp;
                return (
                  <th key={c.id} scope="col" className={`${c.number ? "number " : ""}col-${c.id}`} aria-sort={on ? (sort.down ? "descending" : "ascending") : undefined}>
                    {c.sort ? (
                      <button type="button" onClick={() => setSort({ id: c.id, down: on ? !sort.down : Boolean(c.number) })}>
                        {c.label} <Icon size={14} />
                      </button>
                    ) : (
                      <span className="sr">{c.label}</span>
                    )}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {sorted(rows, columns, sort).map((r) => (
              // The first cell holds a real button or link. Clicking elsewhere in the row is a shortcut for the mouse.
              <tr key={rowKey(r)} className={onOpen ? "opens" : undefined} onClick={(e) => onOpen && !(e.target as Element).closest("a,button") && onOpen(r)}>
                {columns.map((c, i) =>
                  i === 0 ? (
                    <th key={c.id} scope="row">
                      {c.cell(r)}
                    </th>
                  ) : (
                    <td key={c.id} className={`${c.number ? "number " : ""}col-${c.id}`} data-label={c.sort ? c.label : undefined}>
                      {c.cell(r)}
                    </td>
                  ),
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
