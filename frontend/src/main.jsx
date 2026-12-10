import React, { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import {
  ArrowRight, ArrowUpRight, BriefcaseBusiness,
  CalendarDays, CalendarOff, Check, ChevronRight, CircleCheck, Clock3,
  ClipboardList, CreditCard, FileBadge, FileText, HeartPulse, LayoutGrid, List,
  LogOut, Plus, Receipt, Search, Send, UserMinus, UserPlus, Users, Wallet, X
} from 'lucide-react';
import './style.css';

const STATUS = {
  submitted: 'Подана', in_progress: 'В работе', completed: 'Выполнена', rejected: 'Отклонена'
};
const ICON = {
  hire: UserPlus, dismissal: UserMinus, paid_leave: CalendarDays, unpaid_leave: CalendarOff,
  sick_leave: HeartPulse, income: FileBadge, payslip: FileText, bank: CreditCard, expenses: Receipt
};
const ROLE = { employee: 'Сотрудник', accountant: 'Бухгалтерия' };
const dateFormat = new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'Europe/Moscow' });
const timeFormat = new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Moscow' });
const todayFormat = new Intl.DateTimeFormat('ru-RU', { weekday: 'long', day: 'numeric', month: 'long', timeZone: 'Europe/Moscow' });
const number = id => 'HR-' + String(id).padStart(4, '0');

async function api(path, method = 'GET', body) {
  const response = await fetch('/api' + path, {
    method,
    headers: body ? { 'Content-Type': 'application/json' } : {},
    body: body ? JSON.stringify(body) : undefined
  });
  const result = await response.json().catch(() => null);
  if (!response.ok) {
    const error = new Error(result?.detail || (response.status === 429 ? 'Слишком много попыток входа. Повторите чуть позже.' : 'Не удалось связаться с сервером.'));
    error.status = response.status;
    throw error;
  }
  return result;
}

function Brand() {
  return <div className="brand"><div className="brand-icon"><BriefcaseBusiness size={19} /></div><div>rabotnichek<small>Рабочее пространство</small></div></div>;
}

function Badge({ status }) {
  return <span className={'badge ' + status}><i />{STATUS[status]}</span>;
}

function ErrorBox({ error }) {
  return error ? <div className="error" role="alert">{error}</div> : null;
}

function Login({ onLogin }) {
  const [demo, setDemo] = useState(false);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => { api('/config').then(value => setDemo(value.demo)).catch(() => {}); }, []);

  async function submit(credentials) {
    setBusy(true);
    setError('');
    try { onLogin(await api('/login', 'POST', credentials)); }
    catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  return <main className="login">
    <section className="login-brand">
      <Brand />
      <div className="login-story"><span className="hero-label"><span /> Кадровый сервис</span><h1>Кадровые заявки<br />в одном месте.</h1><p>Подавайте заявки, отслеживайте их статус и получайте ответы от бухгалтерии.</p></div>
      <div className="orbit" aria-hidden="true"><i /><i /><i /><i /></div>
    </section>
    <section className="login-panel">
      <div className="login-form">
        <h2>Вход в rabotnichek</h2><p className="muted">Укажите рабочую почту и пароль.</p>
        <form onSubmit={event => { event.preventDefault(); submit({ email, password }); }}>
          <label>Рабочая почта<input type="email" autoComplete="username" required value={email} onChange={event => setEmail(event.target.value)} placeholder="name@company.ru" /></label>
          <label>Пароль<input type="password" autoComplete="current-password" required value={password} onChange={event => setPassword(event.target.value)} placeholder="Введите пароль" /></label>
          <ErrorBox error={error} />
          <button className="button primary wide" disabled={busy}>Войти <ArrowRight size={17} /></button>
        </form>
        {demo && <div className="demo"><p>Демонстрационный вход</p>
          <button className="button secondary" disabled={busy} onClick={() => submit({ email: 'employee@hr.local', password: 'EmployeeDemo123' })}><Users size={16} /> Сотрудник</button>
          <button className="button secondary" disabled={busy} onClick={() => submit({ email: 'accountant@hr.local', password: 'AccountantDemo123' })}><Wallet size={16} /> Бухгалтерия</button>
        </div>}
      </div>
    </section>
  </main>;
}

function Dialog({ title, onClose, children }) {
  const ref = useRef(null);
  useEffect(() => { ref.current.showModal(); }, []);
  return <dialog ref={ref} className="dialog" aria-labelledby="dialog-title" onCancel={event => { event.preventDefault(); onClose(); }}>
    <div className="dialog-head"><h2 id="dialog-title">{title}</h2><button className="icon-button" aria-label="Закрыть" onClick={onClose}><X size={21} /></button></div>
    {children}
  </dialog>;
}

function NewTicket({ initialKind, catalog, onClose, onCreated, call }) {
  const [kind, setKind] = useState(initialKind);
  const [details, setDetails] = useState({});
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try { onCreated(await call('/tickets', 'POST', { kind, details, note })); }
    catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  return <Dialog title="Новая заявка" onClose={onClose}>
    <form className="dialog-body" onSubmit={submit}>
      <label>Вид заявки<select required value={kind} onChange={event => { setKind(event.target.value); setDetails({}); setError(''); }}>
        <option value="">Выберите вид заявки</option>
        {Object.entries(catalog).map(([key, item]) => <option key={key} value={key}>{item.label}</option>)}
      </select></label>
      {kind && <p className="form-description">{catalog[kind].description}</p>}
      <div className="field-grid" key={kind}>
        {catalog[kind]?.fields.map(({ key, label, kind: type }) => <label key={key}>{label}<input required
          type={['date', 'month'].includes(type) ? type : 'text'}
          min={key === 'end' ? details.start : undefined}
          inputMode={type === 'money' ? 'decimal' : ['year', 'bic', 'account'].includes(type === 'year' ? type : key) ? 'numeric' : undefined}
          maxLength={{ year: 4, bic: 9, account: 20 }[type === 'year' ? type : key] ?? 240}
          value={details[key] ?? ''} onChange={event => setDetails({ ...details, [key]: event.target.value })} /></label>)}
      </div>
      <label>Комментарий <span className="muted">(необязательно)</span><textarea rows={3} maxLength={2000} value={note} onChange={event => setNote(event.target.value)} /></label>
      <ErrorBox error={error} />
      <div className="dialog-actions"><button type="button" className="button secondary" onClick={onClose}>Отмена</button><button className="button primary" disabled={!kind || busy}><Send size={16} /> Отправить</button></div>
    </form>
  </Dialog>;
}

function TicketDetail({ id, catalog, accountant, onClose, onUpdate, call }) {
  const [ticket, setTicket] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [comment, setComment] = useState('');
  useEffect(() => {
    let active = true;
    call('/tickets/' + id).then(value => { if (active) setTicket(value); }).catch(err => { if (active) setError(err.message); });
    return () => { active = false; };
  }, [id, call]);

  async function change(status) {
    setError('');
    if (status === 'rejected' && !comment.trim()) { setError('Укажите причину отклонения.'); return; }
    setBusy(true);
    try {
      const updated = await call('/tickets/' + id + '/status', 'PATCH', { status, comment });
      setTicket(updated);
      setComment('');
      onUpdate(updated);
    } catch (err) {
      setError(err.message);
      if (err.status === 409) {
        try {
          const updated = await call('/tickets/' + id);
          setTicket(updated);
          onUpdate(updated);
        } catch { /* The original conflict remains visible. */ }
      }
    } finally { setBusy(false); }
  }

  const item = ticket && catalog[ticket.kind];
  const actionable = accountant && ['submitted', 'in_progress'].includes(ticket?.status);
  return <Dialog title={number(id)} onClose={onClose}><div className="dialog-body">
    {ticket && <>
      <div className="detail-title"><h3>{item.label}</h3><Badge status={ticket.status} /></div>
      <dl className="detail-grid"><div><dt>Автор</dt><dd>{ticket.author}</dd></div><div><dt>Дата подачи</dt><dd>{dateFormat.format(new Date(ticket.created))}</dd></div>
        {item.fields.map(field => <div key={field.key}><dt>{field.label}</dt><dd>{field.kind === 'date' ? dateFormat.format(new Date(ticket.details[field.key])) : ticket.details[field.key]}</dd></div>)}
        {ticket.note && <div className="detail-note"><dt>Комментарий сотрудника</dt><dd>{ticket.note}</dd></div>}
      </dl>
      <h3 className="history-title">История обработки</h3>
      <ol className="history">{ticket.history.map((event, index) => <li key={index}><div><strong>{STATUS[event.status]}</strong><time>{timeFormat.format(new Date(event.created))}</time></div><span>{event.actor}</span>{event.comment && <p>{event.comment}</p>}</li>)}</ol>
      {actionable && <label>Комментарий бухгалтерии<textarea value={comment} onChange={event => setComment(event.target.value)} rows={2} maxLength={2000} placeholder="Для отклонения укажите причину" /></label>}
    </>}
    {!ticket && !error && <p className="muted">Загрузка заявки…</p>}
    <ErrorBox error={error} />
    {actionable && <div className="dialog-actions"><button className="button secondary danger" disabled={busy} onClick={() => change('rejected')}>Отклонить</button>
      {ticket.status === 'submitted' ? <button className="button primary" disabled={busy} onClick={() => change('in_progress')}><Clock3 size={16} /> Взять в работу</button>
        : <button className="button primary" disabled={busy} onClick={() => change('completed')}><Check size={17} /> Отметить выполненной</button>}
    </div>}
  </div></Dialog>;
}

function TelegramSettings({ call, initial, onUpdate, onClose }) {
  const [settings, setSettings] = useState(initial);
  const [url, setUrl] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function refresh() {
    const current = await call('/telegram');
    setSettings(current);
    onUpdate(current);
    if (current.linked) setUrl('');
  }

  async function act(method) {
    setBusy(true);
    setError('');
    try {
      if (method === 'POST') setUrl((await call('/telegram/link', method)).url);
      else if (method === 'DELETE') {
        await call('/telegram/link', method);
        setUrl('');
      }
      await refresh();
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  return <Dialog title="Telegram" onClose={onClose}><div className="dialog-body">
    <p>{settings.linked ? 'Telegram привязан к вашей учётной записи.' : 'Привяжите Telegram, чтобы работать с заявками в чате.'}</p>
    {url && <p className="muted">Ссылка действует 10 минут. Откройте её в Telegram и нажмите «Запустить».</p>}
    <ErrorBox error={error} />
    <div className="dialog-actions">
      {settings.linked ? <button className="button secondary danger" disabled={busy} onClick={() => act('DELETE')}>Отключить Telegram</button>
        : url ? <><button className="button secondary" disabled={busy} onClick={() => act('GET')}>Проверить привязку</button>
          <a className="button primary telegram-button" href={url} target="_blank" rel="noreferrer">Открыть Telegram <ArrowUpRight size={16} /></a></>
        : <button className="button primary" disabled={busy || !settings.bot} onClick={() => act('POST')}>Получить ссылку</button>}
    </div>
  </div></Dialog>;
}

function TicketTable({ tickets, catalog, accountant, open }) {
  return <div className="table-scroll"><table><thead><tr><th>Заявка</th>{accountant && <th className="table-meta">Сотрудник</th>}<th className="table-meta">Дата подачи</th><th>Статус</th><th><span className="sr-only">Действие</span></th></tr></thead>
    <tbody>{tickets.map(ticket => {
      const Icon = ICON[ticket.kind] || FileText;
      return <tr key={ticket.id}>
        <td><button className="ticket-link" onClick={() => open(ticket.id)}><span className="type-icon"><Icon size={18} /></span><span><strong>{catalog[ticket.kind].label}</strong><small>{number(ticket.id)}<span className="mobile-meta"> · {dateFormat.format(new Date(ticket.created))}{accountant && <><br />{ticket.author}</>}</span></small></span></button></td>
        {accountant && <td className="table-meta">{ticket.author}</td>}
        <td className="table-meta">{dateFormat.format(new Date(ticket.created))}</td><td><Badge status={ticket.status} /></td>
        <td><button className="icon-button row-arrow" onClick={() => open(ticket.id)} aria-label={'Открыть ' + number(ticket.id)}><ChevronRight size={18} /></button></td>
      </tr>;
    })}</tbody></table>
    {!tickets.length && <div className="empty"><ClipboardList size={28} /><h3>Заявок нет</h3><p>Здесь появятся заявки, подходящие под выбранные условия.</p></div>}
  </div>;
}

function Workspace({ user, onExit }) {
  const accountant = user.role === 'accountant';
  const [page, setPage] = useState('home');
  const [tickets, setTickets] = useState([]);
  const [catalog, setCatalog] = useState(null);
  const [error, setError] = useState('');
  const [status, setStatus] = useState('');
  const [query, setQuery] = useState('');
  const [kind, setKind] = useState(null);
  const [selected, setSelected] = useState(null);
  const [telegram, setTelegram] = useState(null);
  const [showTelegram, setShowTelegram] = useState(false);
  const [notice, setNotice] = useState('');
  const call = React.useCallback(async (...args) => {
    try { return await api(...args); }
    catch (err) { if (err.status === 401) onExit(); throw err; }
  }, [onExit]);

  const load = React.useCallback(async () => {
    setError('');
    try {
      const [types, requests, integration] = await Promise.all([call('/catalog'), call('/tickets'), call('/telegram')]);
      setTelegram(integration);
      setCatalog(types);
      setTickets(requests);
    } catch (err) { setError(err.message); }
  }, [call]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!notice) return;
    const timeout = setTimeout(() => setNotice(''), 3500);
    return () => clearTimeout(timeout);
  }, [notice]);

  function navigate(next, filter = '') {
    setPage(next);
    setStatus(filter);
    setQuery('');
    if (next !== 'catalog') load();
  }

  const listLabel = accountant ? 'Все заявки' : 'Мои заявки';
  const initials = user.name.split(' ').map(part => part[0]).slice(0, 2).join('');
  const nav = [['home', LayoutGrid, 'Обзор'], ['tickets', List, listLabel], ...(!accountant ? [['catalog', ClipboardList, 'Виды заявок']] : [])];
  const stats = [
    ['', 'Всего заявок', ClipboardList, 'total'],
    ['submitted', 'Новые', Send, 'submitted'],
    ['in_progress', 'В работе', Clock3, 'in_progress'],
    ['completed', 'Выполнено', CircleCheck, 'completed']
  ];
  const filtered = tickets.filter(ticket => {
    const words = [number(ticket.id), catalog?.[ticket.kind]?.label, ticket.author].join(' ').toLowerCase();
    return (!status || ticket.status === status) && words.includes(query.trim().toLowerCase());
  });

  async function logout() {
    try { await api('/logout', 'POST'); onExit(); }
    catch (err) { setError(err.message); }
  }

  return <div className="workspace">
    <aside className="sidebar">
      <Brand />
      <div className="nav-caption">Рабочий кабинет</div>
      <nav aria-label="Основное меню">{nav.map(([key, Icon, text]) => <button key={key} className={page === key ? 'active' : ''} aria-current={page === key ? 'page' : undefined} onClick={() => navigate(key)}><Icon size={19} /><span>{text}</span></button>)}</nav>
      <div className="sidebar-bottom"><span className="avatar">{initials}</span><div className="profile"><strong>{user.name}</strong><small>{ROLE[user.role]}</small></div><button className="icon-button" aria-label="Выйти" title="Выйти" onClick={logout}><LogOut size={18} /></button></div>
    </aside>
    <div className="content">
      <header className="topbar"><div><span>Рабочий кабинет</span><ChevronRight size={15} /><strong>{nav.find(item => item[0] === page)?.[2]}</strong></div><div className="topbar-actions">{(telegram?.bot || telegram?.linked) && <button className="button secondary" onClick={() => setShowTelegram(true)}><Send size={15} /> Telegram</button>}<span className="role-pill"><Users size={15} />{ROLE[user.role]}</span></div></header>
      <main className="main">
        {page === 'home' ? <>
          <div className="page-header"><div><p className="today"><CalendarDays size={15} />{todayFormat.format(new Date())}</p><h1>Обзор</h1></div></div>
          <section className="hero">
            <div className="orbit" aria-hidden="true"><i /><i /><i /><i /></div>
            <div className="hero-content"><span className="hero-label"><span />Кадровые заявки</span><h2>Здравствуйте, {user.name.split(' ')[0]}!</h2>
              <p>{accountant ? 'Просматривайте входящие заявки сотрудников и обновляйте их статус.' : 'Подавайте заявки на отпуск, справки и другие кадровые услуги и следите за их статусом.'}</p>
              {accountant ? <button className="button hero-button" onClick={() => navigate('tickets', 'submitted')}><ArrowRight size={18} /> К новым заявкам</button>
                : <button disabled={!catalog} className="button hero-button" onClick={() => setKind('')}><Plus size={19} /> Новая заявка</button>}
            </div>
          </section>
          <section className="stats" aria-label="Сводка по заявкам">{stats.map(([filter, title, Icon, color]) => <button className="stat" key={color} onClick={() => navigate('tickets', filter)}><span className={'stat-icon ' + color}><Icon size={19} /></span><ArrowUpRight size={16} className="stat-arrow" /><strong>{catalog ? tickets.filter(ticket => !filter || ticket.status === filter).length : '…'}</strong><span>{title}</span></button>)}</section>
        </> : <div className="page-header subpage"><div><h1>{page === 'tickets' ? listLabel : 'Виды заявок'}</h1><p className="muted">{page === 'catalog' ? 'Выберите, с чем нужно обратиться в бухгалтерию.' : accountant ? 'Очередь заявок сотрудников и история их обработки.' : 'Отслеживайте статус отправленных заявок.'}</p></div>
          {!accountant && page === 'tickets' && <button className="button primary" disabled={!catalog} onClick={() => setKind('')}><Plus size={18} /> Новая заявка</button>}
        </div>}
        <ErrorBox error={error} />
        {error && <button className="button secondary retry" onClick={load}>Повторить загрузку</button>}
        {!catalog && !error && <p className="muted" role="status">Загрузка рабочего кабинета…</p>}
        {catalog && (page === 'catalog' ? <section className="catalog-grid">
          {Object.entries(catalog).map(([key, item]) => {
            const Icon = ICON[key] || FileText;
            return <button className="catalog-card" key={key} onClick={() => setKind(key)}><span className="type-icon"><Icon size={21} /></span><ArrowUpRight className="stat-arrow" size={17} /><strong>{item.label}</strong><span>{item.description}</span></button>;
          })}
        </section> : <section className="table-card">
          {page === 'home' ? <div className="table-heading"><div><h2>Последние заявки</h2><p className="muted">{accountant ? 'Недавно поступившие заявки сотрудников' : 'Ваши недавние обращения в бухгалтерию'}</p></div><button className="button secondary" onClick={() => navigate('tickets')}>{listLabel} <ArrowRight size={16} /></button></div>
            : <div className="table-heading filters"><label className="search"><Search size={17} /><input aria-label="Поиск заявок" value={query} onChange={event => setQuery(event.target.value)} placeholder="Поиск заявок" /></label><label className="filter"><span className="sr-only">Статус</span><select value={status} onChange={event => setStatus(event.target.value)}><option value="">Все статусы</option>{Object.entries(STATUS).map(([key, title]) => <option key={key} value={key}>{title}</option>)}</select></label></div>}
          <TicketTable tickets={page === 'home' ? tickets.slice(0, 5) : filtered} catalog={catalog} accountant={accountant} open={setSelected} />
        </section>)}
      </main>
    </div>
    {showTelegram && <TelegramSettings initial={telegram} call={call} onUpdate={setTelegram} onClose={() => setShowTelegram(false)} />}
    {kind !== null && <NewTicket initialKind={kind} catalog={catalog} call={call} onClose={() => setKind(null)}
      onCreated={ticket => { setTickets(list => [ticket, ...list]); setKind(null); setPage('tickets'); setStatus(''); setQuery(''); setNotice(number(ticket.id) + ' отправлена в бухгалтерию'); }} />}
    {selected !== null && <TicketDetail key={selected} id={selected} catalog={catalog} accountant={accountant} call={call} onClose={() => setSelected(null)}
      onUpdate={ticket => setTickets(list => list.map(item => item.id === ticket.id ? ticket : item))} />}
    {notice && <div className="toast" role="status"><CircleCheck size={19} />{notice}<button className="icon-button" aria-label="Закрыть уведомление" onClick={() => setNotice('')}><X size={17} /></button></div>}
  </div>;
}

function App() {
  const [user, setUser] = useState(undefined);
  const [error, setError] = useState('');
  const exit = React.useCallback(() => setUser(null), []);
  const restore = React.useCallback(() => {
    setError('');
    api('/me').then(setUser).catch(err => { if (err.status === 401) exit(); else setError(err.message); });
  }, [exit]);
  useEffect(() => { restore(); }, [restore]);
  if (user === undefined) return <main className="loading">{error ? <><ErrorBox error={error} /><button className="button secondary" onClick={restore}>Повторить</button></> : 'Загрузка rabotnichek…'}</main>;
  return user ? <Workspace user={user} onExit={exit} /> : <Login onLogin={setUser} />;
}

createRoot(document.getElementById('root')).render(<App />);
