import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useWorkspace } from "../workspace/WorkspaceContext";
import AdminIcon from "../../layouts/AdminIcon";
import { loadDashboard } from "./dashboardApi";
import styles from "./DashboardPage.module.css";

const number = new Intl.NumberFormat("hr-HR", { maximumFractionDigits: 1 });
const money = new Intl.NumberFormat("hr-HR", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
const duration = (minutes) =>
  `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
const sourceLabel = { whatsapp: "WhatsApp", admin: "Ručno", import: "Uvezeno" };
const formatTime = (iso, zone) =>
  new Intl.DateTimeFormat("hr-HR", {
    timeZone: zone,
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).format(new Date(iso));
const formatDay = (date, zone) =>
  new Intl.DateTimeFormat("hr-HR", {
    timeZone: zone,
    day: "numeric",
    month: "short",
    year: "numeric",
  }).format(new Date(date));
const formatLocalDate = (date) =>
  new Intl.DateTimeFormat("hr-HR", {
    timeZone: "UTC",
    weekday: "long",
    day: "numeric",
    month: "long",
    year: "numeric",
  }).format(new Date(`${date}T12:00:00Z`));

function Metric({ icon, label, value, detail }) {
  return (
    <article className={styles.metric}>
      <div className={styles.metricTop}>
        <span className={styles.metricIcon}>
          <AdminIcon name={icon} />
        </span>
        <span className={styles.label}>{label}</span>
      </div>
      <strong className={styles.value}>{value}</strong>
      <p className={styles.muted}>{detail}</p>
    </article>
  );
}

export default function DashboardPage() {
  const { workspace, role, onLogout, refresh } = useWorkspace();
  const [state, setState] = useState({ data: null, error: "", status: 0 });
  const [version, setVersion] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setState({ data: null, error: "", status: 0 });
    loadDashboard(workspace, controller.signal)
      .then((data) => {
        if (!controller.signal.aborted)
          setState({ data, error: "", status: 0 });
      })
      .catch((err) => {
        if (controller.signal.aborted) return;
        if (err.status === 401) {
          onLogout();
          return;
        }
        setState({
          data: null,
          error: err.message || "Učitavanje nije uspjelo.",
          status: err.status,
        });
      });
    return () => controller.abort();
  }, [workspace, version, onLogout]);
  const { data, error, status } = state;
  const reload = () => setVersion((v) => v + 1);
  if (!data)
    return (
      <section className={styles.panel} role={error ? "alert" : "status"}>
        <h2 className={styles.heading}>
          {error ? "Pregled nije dostupan" : "Učitavanje pregleda…"}
        </h2>
        {error && (
          <>
            <p className={styles.muted}>{error}</p>
            <button
              type="button"
              className={styles.action}
              onClick={status === 403 ? refresh : reload}
            >
              {status === 403 ? "Osvježi pristup" : "Pokušaj ponovno"}
            </button>
          </>
        )}
      </section>
    );
  const {
    counts,
    occupancy_percent,
    capacity_minutes,
    occupied_minutes,
    remaining_free_minutes,
    timezone,
    upcoming,
  } = data;
  const total = Object.values(counts).reduce((sum, n) => sum + n, 0);
  const amount = data.booking_values?.length
    ? data.booking_values
        .map((v) => `${money.format(Number(v.amount))} ${v.currency}`)
        .join(" + ")
    : "—";
  return (
    <div className={styles.dashboard}>
      <section className={styles.hero} aria-label="Današnji pregled">
        <div>
          <p className={styles.eyebrow}>DANAS · {formatLocalDate(data.date)}</p>
          <h2 className={styles.heroTitle}>
            {role === "owner" ? workspace.salon_name : workspace.employee_name}
          </h2>
          <p className={styles.muted}>
            Ažurirano u {formatTime(data.generated_at, timezone)} · {timezone}
          </p>
        </div>
      </section>
      {role === "owner" &&
        (data.schedule_published === false ||
          data.next_week_published === false) && (
          <section className={styles.panel} aria-label="Objava rasporeda">
            <h2 className={styles.heading}>
              {data.schedule_published === false
                ? "Ovaj tjedan još nije objavljen"
                : "Sljedeći tjedan još nije objavljen"}
            </h2>
            <p className={styles.muted}>
              Klijenti ne mogu rezervirati u neobjavljenim tjednima. Postojeće
              rezervacije ostaju.
            </p>
            <Link className={styles.textLink} to="/working-hours">
              Radno vrijeme
            </Link>
          </section>
        )}
      <section className={styles.metrics} aria-label="Dnevni pokazatelji">
        <Metric
          icon="booking"
          label="Današnje rezervacije"
          value={number.format(total)}
          detail={`${counts.confirmed} potvrđenih · ${counts.no_show} nedolazaka · ${counts.completed} završenih${counts.cancelled ? ` · ${counts.cancelled} otkazanih` : ""}`}
        />

        <Metric
          icon="clock"
          label="Preostali termini danas"
          value={number.format(data.remaining_appointments)}
          detail="Termini koji tek slijede"
        />
        <Metric
          icon="chart"
          label="Popunjenost rasporeda"
          value={
            occupancy_percent === null
              ? "—"
              : `${number.format(occupancy_percent)} %`
          }
          detail={`${duration(occupied_minutes)} od ${duration(capacity_minutes)}`}
        />
        {role === "owner" ? (
          <Metric
            icon="card"
            label="Vrijednost rezervacija"
            value={amount}
            detail={`Potvrđene i završene, ne naplaćeni prihod.${data.unpriced_count ? ` Bez cijene: ${data.unpriced_count}.` : ""}`}
          />
        ) : (
          <Metric
            icon="booking"
            label="Nedolasci i otkazivanja"
            value={counts.no_show + counts.cancelled}
            detail={`${counts.no_show} nedolazaka · ${counts.cancelled} otkazanih`}
          />
        )}
      </section>
      <div className={styles.columns}>
        <section className={styles.panel} aria-label="Nadolazeće rezervacije">
          <div className={styles.panelHeader}>
            <div>
              <h2 className={styles.heading}>Nadolazeći termini</h2>
              <p className={styles.muted}>
                Sljedećih najviše 8 potvrđenih rezervacija.
              </p>
            </div>
            <Link className={styles.textLink} to="/calendar">
              Kalendar
            </Link>
          </div>
          {upcoming.length === 0 ? (
            <p className={styles.empty}>
              Nema nadolazećih potvrđenih rezervacija.
            </p>
          ) : (
            <ul className={styles.appointments}>
              {[...upcoming]
                .sort(
                  (a, b) =>
                    Date.parse(a.starts_at) - Date.parse(b.starts_at) ||
                    a.id.localeCompare(b.id),
                )
                .map((a) => (
                  <li key={a.id} className={styles.appointment}>
                    <div className={styles.appointmentTime}>
                      <strong>{formatTime(a.starts_at, timezone)}</strong>
                      <span>{formatDay(a.starts_at, timezone)}</span>
                      <span>do {formatTime(a.ends_at, timezone)}</span>
                    </div>
                    <div className={styles.appointmentInfo}>
                      <strong>{a.service_name}</strong>
                      <span>{a.customer_name || "Klijent bez imena"}</span>
                      {role === "owner" && <span>{a.employee_name}</span>}
                    </div>
                    <span className={styles.source}>
                      {sourceLabel[a.source]}
                    </span>
                  </li>
                ))}
            </ul>
          )}
        </section>
        <section className={styles.panel} aria-label="Status rezervacija">
          <h2 className={styles.heading}>Status rezervacija</h2>
          <p className={styles.muted}>Termini s početkom tijekom dana.</p>
          <div className={styles.statuses}>
            {[
              ["Potvrđene", "confirmed"],
              ["Završene", "completed"],
              ["Otkazane", "cancelled"],
              ["Nedolasci", "no_show"],
            ].map(([label, key]) => (
              <div key={key} className={styles.statusItem}>
                <div className={styles.statusLabel}>
                  <span>{label}</span>
                  <strong>{counts[key]}</strong>
                </div>
                <div className={styles.track}>
                  <div
                    className={`${styles.fill} ${styles[key]}`}
                    style={{
                      width: `${total ? (100 * counts[key]) / total : 0}%`,
                    }}
                  />
                </div>
              </div>
            ))}
          </div>
          <p className={styles.muted}>
            {role === "owner"
              ? `Aktivnih zaposlenika: ${data.active_employees}. `
              : ""}
            Popunjenost se računa prema radnom vremenu, pauzama, blokadama i
            rezervacijama aktivnih zaposlenika.
          </p>
        </section>
      </div>
    </div>
  );
}
