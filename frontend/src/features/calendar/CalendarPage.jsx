import { useConfirm } from "../../layouts/useConfirm";
import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  calendarView,
  apiCalendarView,
  listAppointments,
} from "./calendarViews";
import AppointmentList from "./AppointmentList";
import { useWorkspace } from "../workspace/WorkspaceContext";
import { calendarRequest } from "./calendarApi";
import {
  shiftDate,
  timeLabel,
  dateLabel,
  statusLabel,
  sourceLabel,
  allowedActions,
} from "./calendarDates";
import BookingForm from "./BookingForm";
import { AppointmentEdit, BlockForm, localDay } from "./CalendarEditForms";
import ReservationDialog from "./ReservationDialog";
import AppointmentContact from "./AppointmentContact";
import styles from "./CalendarPage.module.css";
const actionLabel = {
  cancelled: "Otkaži",
  completed: "Označi završeno",
  no_show: "Označi nedolazak",
};
const blockLabel = {
  break: "Pauza",
  vacation: "Godišnji odmor",
  sick_leave: "Bolovanje",
  personal: "Privatno",
  other: "Blokada",
};

export default function CalendarPage() {
  const ask = useConfirm();
  const { workspace, role, onLogout, refresh } = useWorkspace();
  const [params, setParams] = useSearchParams();
  const view = calendarView(params.get("view")),
    apiView = apiCalendarView(view);
  const [search, setSearch] = useState("");
  const setView = (value) => {
    const next = new URLSearchParams(params);
    next.set("view", value);
    setParams(next, { replace: true });
  };
  const [day, setDay] = useState(""),
    [version, setVersion] = useState(0),
    [data, setData] = useState(null),
    [error, setError] = useState(""),
    [errorStatus, setErrorStatus] = useState(0),
    [loading, setLoading] = useState(true),
    [employee, setEmployee] = useState(() =>
      role === "owner" ? params.get("employee") || "" : "",
    ),
    [filter, setFilter] = useState("all"),
    [form, setForm] = useState(false),
    [chosen, setChosen] = useState(null),
    [pending, setPending] = useState(""),
    [notice, setNotice] = useState("");
  const [edit, setEdit] = useState(null),
    [blockForm, setBlockForm] = useState(false);
  const actionLock = useRef(false),
    lastRequest = useRef(0);
  const closeEdits = () => {
    setEdit(null);
    setBlockForm(false);
  };
  const onError = useCallback(
    (e) => {
      if (e.status === 401) onLogout();
      else if (e.status === 403) {
        setErrorStatus(403);
        setError(e.message);
        setData(null);
        setForm(false);
        setChosen(null);
        setEdit(null);
        setBlockForm(false);
      }
    },
    [onLogout],
  );
  useEffect(() => {
    let controller;
    let active = true;
    async function load(background = false) {
      if (!active) return;
      controller?.abort();
      controller = new AbortController();
      const signal = controller.signal;
      const request = ++lastRequest.current;
      if (!background) {
        setLoading(true);
        setError("");
        setErrorStatus(0);
        setData(null);
      }
      try {
        const result = await calendarRequest(
          workspace,
          "calendar",
          { day, view: apiView },
          { signal },
        );
        if (!signal.aborted && active && request === lastRequest.current) {
          setData(result);
          setError("");
          setErrorStatus(0);
          setLoading(false);
        }
      } catch (e) {
        if (signal.aborted || !active) return;
        onError(e);
        setData(null);
        setError(e.message);
        setErrorStatus(e.status);
        setLoading(false);
      }
    }
    load();
    const timer = setInterval(() => {
      if (document.visibilityState === "visible" && !actionLock.current)
        load(true);
    }, 30000);
    return () => {
      active = false;
      controller?.abort();
      clearInterval(timer);
    };
  }, [workspace, day, apiView, version, onError]);
  const reload = () => setVersion((v) => v + 1);
  const navigateDate = (value) => {
    setChosen(null);
    setForm(false);
    closeEdits();
    setDay(value);
  };
  const manage = (role === "owner" && data?.can_manage === true) ||
    (role === "employee" && data?.can_edit === true);
  const showPrice = role === "owner" && data?.can_manage === true;
  const activeChoice =
    chosen &&
    data?.days.flatMap((d) => d.appointments).find((a) => a.id === chosen);
  const format = (iso) => timeLabel(iso, data.timezone);
  async function changeStatus(status) {
    if (actionLock.current || !activeChoice) return;
    actionLock.current = true;
    setPending(status);
    setNotice("");
    setError("");
    try {
      await calendarRequest(
        workspace,
        `appointments/${activeChoice.id}/status`,
        {},
        { body: { status, version: activeChoice.version } },
      );
      setChosen(null);
      setNotice("Status rezervacije je ažuriran.");
      reload();
    } catch (e) {
      onError(e);
      setNotice(e.message + " Provjerite raspored.");
      setChosen(null);
      reload();
    } finally {
      actionLock.current = false;
      setPending("");
    }
  }
  function saved(message, targetDay) {
    closeEdits();
    setChosen(null);
    setNotice(message);
    if (targetDay) setDay(targetDay);
    reload();
  }
  async function removeBlock(block, worker) {
    if (
      actionLock.current ||
      !(await ask(
        `Blokada od ${localDay(block.full_start, data.timezone)} ${format(block.full_start)} do ${localDay(block.full_end, data.timezone)} ${format(block.full_end)} bit će uklonjena.`,
        { title: "Ukloniti blokadu?", confirmLabel: "Ukloni", danger: true },
      )) ||
      actionLock.current
    )
      return;
    actionLock.current = true;
    setPending(block.id);
    setNotice("");
    try {
      await calendarRequest(
        workspace,
        `calendar/blocks/${block.id}/remove`,
        {},
        { body: { employee_id: worker } },
      );
      saved("Blokada je uklonjena.");
    } catch (e) {
      onError(e);
      setNotice(e.message);
      reload();
    } finally {
      actionLock.current = false;
      setPending("");
    }
  }
  if (!data)
    return (
      <section className={styles.panel} role={error ? "alert" : "status"}>
        <h2 className={styles.heading}>
          {error ? "Raspored nije dostupan" : "Učitavanje rasporeda…"}
        </h2>
        {error && (
          <>
            <p className={styles.error}>{error}</p>
            <button
              className={styles.button}
              onClick={errorStatus === 403 ? refresh : reload}
            >
              Pokušaj ponovno
            </button>
          </>
        )}
      </section>
    );
  const workers = Object.fromEntries(data.employees.map((e) => [e.id, e.name]));
  return (
    <div className={styles.calendar}>
      <section
        className={`${styles.panel} ${styles.calendarControls}`}
        aria-label="Kontrole kalendara"
      >
        <div className={styles.sectionHeader}>
          <div>
            <div className={styles.periodLabel}>
              {data.days.length > 1 ? "Odabrani tjedan" : "Odabrani dan"}
            </div>
            <h2 className={styles.periodHeading}>
              {dateLabel(data.days[0].date)}
              {data.days.length > 1
                ? ` – ${dateLabel(data.days.at(-1).date)}`
                : ""}
            </h2>
            {data.days.some((d) => d.date === data.today) && (
              <span className={styles.currentPeriod}>
                {data.days.length > 1 ? "Trenutni tjedan" : "Danas"}
              </span>
            )}
          </div>
          {manage && (
            <div className={`${styles.group} ${styles.creationActions}`}>
              <button
                type="button"
                className={styles.primary}
                onClick={() => {
                  setChosen(null);
                  closeEdits();
                  setForm((v) => !v);
                }}
              >
                + Nova rezervacija
              </button>
              <button
                type="button"
                className={styles.button}
                onClick={() => {
                  setChosen(null);
                  setForm(false);
                  setEdit(null);
                  setBlockForm((v) => !v);
                }}
              >
                Blokiraj vrijeme
              </button>
            </div>
          )}
        </div>
        <div className={styles.toolbar}>
          <div className={`${styles.group} ${styles.dateNavigation}`}>
            <button
              className={styles.button}
              type="button"
              aria-label="Prethodno razdoblje"
              onClick={() =>
                navigateDate(
                  shiftDate(data.selected_date, apiView === "week" ? -7 : -1),
                )
              }
            >
              ‹
            </button>
            <button
              className={styles.button}
              type="button"
              onClick={() => navigateDate(data.today)}
            >
              Danas
            </button>
            <button
              className={styles.button}
              type="button"
              aria-label="Sljedeće razdoblje"
              onClick={() =>
                navigateDate(
                  shiftDate(data.selected_date, apiView === "week" ? 7 : 1),
                )
              }
            >
              ›
            </button>
          </div>
          <label className={`${styles.field} ${styles.dateField}`}>
            Datum
            <input
              type="date"
              value={data.selected_date}
              onChange={(e) => {
                if (e.target.value) navigateDate(e.target.value);
              }}
            />
          </label>
          <div className={`${styles.group} ${styles.viewTabs}`}>
            {["day", "week", "list"].map((v) => (
              <button
                type="button"
                className={`${styles.button} ${view === v ? styles.selected : ""}`}
                aria-pressed={view === v}
                key={v}
                onClick={() => {
                  setChosen(null);
                  setForm(false);
                  closeEdits();
                  setView(v);
                }}
              >
                {{ day: "Dan", week: "Tjedan", list: "Popis" }[v]}
              </button>
            ))}
          </div>
          {role === "owner" && (
            <label className={`${styles.field} ${styles.employeeFilter}`}>
              Zaposlenik
              <select
                value={employee}
                onChange={(e) => {
                  setEmployee(e.target.value);
                  setChosen(null);
                  closeEdits();
                }}
              >
                <option value="">Svi zaposlenici</option>
                {data.employees.map((e) => (
                  <option key={e.id} value={e.id}>
                    {e.name}
                    {e.active ? "" : " (neaktivan)"}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label className={`${styles.field} ${styles.statusFilter}`}>
            Status
            <select value={filter} onChange={(e) => setFilter(e.target.value)}>
              <option value="all">Svi statusi</option>
              {Object.entries(statusLabel).map(([v, label]) => (
                <option key={v} value={v}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          {view === "list" && (
            <label className={`${styles.field} ${styles.searchField}`}>
              Pretraži rezervacije
              <input
                type="search"
                value={search}
                maxLength={100}
                placeholder="Klijent ili usluga"
                onChange={(e) => {
                  setSearch(e.target.value);
                  setChosen(null);
                  closeEdits();
                }}
              />
            </label>
          )}
          <button
            className={`${styles.button} ${styles.refreshControl}`}
            type="button"
            onClick={reload}
          >
            Osvježi
          </button>
        </div>
      </section>
      {data.days.some((d) => d.published === false) && (
        <p role="status" className={styles.notice}>
          Raspored nije objavljen. Nove rezervacije nisu dostupne u
          neobjavljenim tjednima. Postojeće rezervacije ostaju.
        </p>
      )}
      {notice && (
        <p role="status" className={styles.notice}>
          {notice}
        </p>
      )}
      {form && manage && (
        <ReservationDialog
          label="Nova rezervacija"
          sheet
          allowDismiss={false}
          onDismiss={() => setForm(false)}
        >
          <BookingForm
            workspace={workspace}
            initialDay={
              data.selected_date < data.today ? data.today : data.selected_date
            }
            zone={data.timezone}
            onError={onError}
            onClose={() => setForm(false)}
            onSaved={() => {
              setForm(false);
              setNotice("Rezervacija je spremljena.");
              reload();
            }}
          />
        </ReservationDialog>
      )}
      {blockForm && manage && (
        <ReservationDialog
          label="Blokiraj vrijeme"
          sheet
          allowDismiss={false}
          onDismiss={() => setBlockForm(false)}
        >
          <BlockForm
            workspace={workspace}
            employees={data.employees}
            initialEmployee={role === "employee" ? workspace.employee_id : employee}
            initialDay={
              data.selected_date < data.today ? data.today : data.selected_date
            }
            onError={onError}
            onClose={() => setBlockForm(false)}
            onSaved={saved}
          />
        </ReservationDialog>
      )}
      {(activeChoice || edit) && (
        <ReservationDialog
          onDismiss={() => setChosen(null)}
          allowDismiss={!pending && !edit}
        >
          {edit && manage && (
            <AppointmentEdit
              key={`${edit.appointment.id}:${edit.mode}`}
              appointment={edit.appointment}
              mode={edit.mode}
              workspace={workspace}
              zone={data.timezone}
              onError={onError}
              onClose={() => setEdit(null)}
              onSaved={saved}
            />
          )}
          {activeChoice && !edit && (
            <section className={styles.panel} aria-label="Detalji rezervacije">
              <div className={styles.sectionHeader}>
                <h2 className={styles.heading}>Detalji rezervacije</h2>
                <button
                  type="button"
                  className={styles.button}
                  disabled={!!pending}
                  onClick={() => setChosen(null)}
                >
                  Zatvori
                </button>
              </div>
              <p
                className={`${styles.detailStatus} ${styles[activeChoice.status]}`}
              >
                {statusLabel[activeChoice.status]}
              </p>
              <dl className={styles.detailRows}>
                {[
                  [
                    "Klijent",
                    activeChoice.customer_name || "Klijent bez imena",
                  ],
                  ["Zaposlenik", activeChoice.employee_name],
                  ["Usluga", activeChoice.service_name],
                  [
                    "Datum",
                    new Intl.DateTimeFormat("hr-HR", {
                      timeZone: data.timezone,
                      dateStyle: "medium",
                    }).format(new Date(activeChoice.starts_at)),
                  ],
                  [
                    "Vrijeme",
                    `${format(activeChoice.starts_at)} – ${format(activeChoice.ends_at)}`,
                  ],
                  [
                    "Trajanje",
                    `${Math.round((Date.parse(activeChoice.ends_at) - Date.parse(activeChoice.starts_at)) / 60000)} min`,
                  ],
                  ...(showPrice ? [["Cijena",
                          activeChoice.price == null
                            ? "—"
                            : `${new Intl.NumberFormat("hr-HR", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(Number(activeChoice.price))} ${activeChoice.currency === "BAM" ? "KM" : activeChoice.currency}`,
                        ],
                      ]
                    : []),
                  ["Izvor rezervacije", sourceLabel[activeChoice.source]],
                ].map(([label, value]) => (
                  <div key={label}>
                    <dt>{label}</dt>
                    <dd>{value}</dd>
                  </div>
                ))}
              </dl>
              <AppointmentContact appointment={activeChoice} manage={manage} />
              <div className={styles.detailNote}>
                <span className={styles.muted}>Napomena</span>
                <p className={styles.note}>
                  {activeChoice.notes || "Nema napomene."}
                </p>
              </div>
              <div className={styles.group}>
                {manage && activeChoice.version && (
                  <>
                    <button
                      className={styles.button}
                      type="button"
                      disabled={!!pending}
                      onClick={() => {
                        setBlockForm(false);
                        setEdit({ mode: "notes", appointment: activeChoice });
                      }}
                    >
                      Uredi napomenu
                    </button>
                    {allowedActions(
                      activeChoice,
                      data.generated_at,
                      manage,
                    ).includes("cancelled") && (
                      <button
                        className={styles.primary}
                        type="button"
                        disabled={!!pending}
                        onClick={() => {
                          setBlockForm(false);
                          setEdit({ mode: "move", appointment: activeChoice });
                        }}
                      >
                        Premjesti rezervaciju
                      </button>
                    )}
                  </>
                )}
                {allowedActions(activeChoice, data.generated_at, manage).map(
                  (status) => (
                    <button
                      type="button"
                      key={status}
                      disabled={!!pending}
                      className={
                        status === "cancelled" ? styles.danger : styles.button
                      }
                      onClick={async () => {
                        if (
                          await ask("Klijent neće automatski dobiti poruku.", {
                            title: `${actionLabel[status]} ovu rezervaciju?`,
                            confirmLabel:
                              status === "cancelled"
                                ? "Otkaži termin"
                                : "Potvrdi",
                            danger:
                              status === "cancelled" || status === "no_show",
                          })
                        )
                          changeStatus(status);
                      }}
                    >
                      {pending === status ? "Spremanje…" : actionLabel[status]}
                    </button>
                  ),
                )}
              </div>
            </section>
          )}
        </ReservationDialog>
      )}
      {view === "list" ? (
        <AppointmentList
          appointments={listAppointments(data.days, {
            employee,
            filter,
            search,
          })}
          timezone={data.timezone}
          onChoose={(id) => {
            setChosen(id);
            setForm(false);
            closeEdits();
          }}
        />
      ) : (
        <div
          className={`${styles.days} ${view === "week" ? styles.week : ""}`}
          aria-label="Raspored termina"
        >
          {data.days.map((d) => {
            const appointments = d.appointments.filter(
              (a) =>
                (!employee || a.employee_id === employee) &&
                (filter === "all" || a.status === filter),
            );
            return (
              <section
                key={d.date}
                className={`${styles.day} ${
                  d.date === data.today ? styles.today : ""
                }`}
              >
                <h3 className={styles.dayTitle}>
                  {dateLabel(d.date)}
                  {d.date === data.today ? " · Danas" : ""}
                </h3>
                {
                  <div className={styles.shifts}>
                    {d.shifts
                      .filter((s) => !employee || s.employee_id === employee)
                      .map((s) => (
                        <div key={s.employee_id} className={styles.shift}>
                          <strong>{workers[s.employee_id]}</strong>
                          <span>
                            {s.intervals.length
                              ? s.intervals
                                  .map(([a, b]) => `${format(a)}–${format(b)}`)
                                  .join(", ")
                              : "Ne radi"}
                          </span>
                          {s.blocks.map((b, i) => (
                            <div key={b.id || i} className={styles.block}>
                              <span>
                                {blockLabel[b.type] || "Blokada"}{" "}
                                {format(b.starts_at)}–{format(b.ends_at)}
                                {b.reason ? ` · ${b.reason}` : ""}
                              </span>
                              {manage &&
                                b.id &&
                                Date.parse(b.full_end) >
                                  Date.parse(data.generated_at) && (
                                  <button
                                    type="button"
                                    className={styles.blockRemove}
                                    disabled={!!pending}
                                    onClick={() =>
                                      removeBlock(b, s.employee_id)
                                    }
                                  >
                                    Ukloni blokadu
                                  </button>
                                )}
                            </div>
                          ))}
                        </div>
                      ))}
                  </div>
                }
                {appointments.length === 0 ? (
                  <p className={styles.muted}>Nema rezervacija.</p>
                ) : (
                  <div className={styles.items}>
                    {appointments.map((a) => (
                      <button
                        key={a.id}
                        type="button"
                        className={`${styles.appointment} ${styles[a.status]}`}
                        onClick={() => {
                          setChosen(a.id);
                          setForm(false);
                          closeEdits();
                        }}
                      >
                        <span className={styles.time}>
                          {format(a.starts_at)} – {format(a.ends_at)}
                        </span>
                        <strong>{a.service_name}</strong>
                        <span>{a.customer_name || "Klijent bez imena"}</span>
                        <span>{a.employee_name}</span>
                        <span className={styles.meta}>
                          {statusLabel[a.status]} · {sourceLabel[a.source]}
                        </span>
                      </button>
                    ))}
                  </div>
                )}
              </section>
            );
          })}
        </div>
      )}
    </div>
  );
}
