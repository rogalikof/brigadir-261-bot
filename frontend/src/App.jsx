import React, { useState, useEffect, useMemo } from 'react';
import {
  LayoutDashboard, Calendar, ClipboardList, FolderGit2, Bell,
  Plus, Edit2, Trash2, Download, Upload, CheckCircle2, Clock, XCircle,
  AlertTriangle, BookOpen, UserCheck, Building, Sparkles,
  Search, RefreshCw, X, Lock, Unlock, KeyRound, ShieldCheck, MoreVertical,
  Users, Ban, Award, Flame, BarChart3, Eye, AtSign, FilePlus2, User
} from 'lucide-react';
import { api, initTelegram } from './api';

const ATTENDANCE_CONFIG = {
  present: { label: 'На паре', short: 'П', color: 'text-emerald-400 bg-emerald-500/15 border-emerald-500/30', btnColor: 'bg-emerald-600 hover:bg-emerald-500 text-white' },
  late: { label: 'Опоздание', short: 'О', color: 'text-amber-400 bg-amber-500/15 border-amber-500/30', btnColor: 'bg-amber-600 hover:bg-amber-500 text-white' },
  absent: { label: 'Не пришёл', short: 'Н', color: 'text-rose-400 bg-rose-500/15 border-rose-500/30', btnColor: 'bg-rose-600 hover:bg-rose-500 text-white' },
  excused: { label: 'Уважительная', short: 'У', color: 'text-sky-400 bg-sky-500/15 border-sky-500/30', btnColor: 'bg-sky-600 hover:bg-sky-500 text-white' },
  unknown: { label: 'Не отмечен', short: '—', color: 'text-slate-400 bg-slate-800/60 border-slate-700/50', btnColor: 'bg-slate-700 hover:bg-slate-600 text-slate-200' }
};

const CATEGORIES = ["Все", "Конспект", "Методичка", "ДЗ", "Шпаргалка", "Другое"];
const CONSTRUCTION_TOOLS = [
  { minDays: 0, icon: '✏️', name: 'Карандаш прораба', desc: 'Черновик заложен! Держи серию 2 недели до первого апгрейда', glow: 'from-slate-500/20 to-indigo-500/20 border-indigo-500/30', bar: 'bg-indigo-500', badge: 'text-indigo-300 bg-indigo-500/15 border-indigo-500/30' },
  { minDays: 14, icon: '📏', name: 'Лазерная рулетка', desc: 'Точность до миллиметра! 2 недели без единого прогула', glow: 'from-emerald-500/25 to-teal-500/15 border-emerald-500/50 shadow-lg shadow-emerald-950/50', bar: 'bg-emerald-500', badge: 'text-emerald-300 bg-emerald-500/15 border-emerald-500/40' },
  { minDays: 28, icon: '🧱', name: 'Мастерок каменщика', desc: 'Крепкая кладка! Целый месяц стабильной работы', glow: 'from-sky-500/25 to-cyan-500/15 border-sky-400/50 shadow-lg shadow-sky-950/50', bar: 'bg-sky-400', badge: 'text-sky-300 bg-sky-500/15 border-sky-400/40' },
  { minDays: 42, icon: '🔨', name: 'Перфоратор Bosch', desc: 'Пробиваешь любую сессию! 6 недель в строю', glow: 'from-amber-500/25 to-orange-500/20 border-amber-400/60 shadow-lg shadow-amber-950/50', bar: 'bg-amber-400', badge: 'text-amber-300 bg-amber-500/20 border-amber-400/50' },
  { minDays: 56, icon: '📐', name: 'Нивелир геодезиста', desc: 'Идеальный уровень! 8 недель безупречной серии', glow: 'from-violet-500/30 to-fuchsia-500/20 border-violet-400/60 shadow-lg shadow-violet-950/60', bar: 'bg-violet-400', badge: 'text-violet-300 bg-violet-500/20 border-violet-400/50' },
  { minDays: 70, icon: '🏗️', name: 'Башенный кран АСиА', desc: 'Легенда стройки ПГС! 10+ недель абсолютного топа', glow: 'from-yellow-400/30 via-amber-500/20 to-rose-500/20 border-yellow-400/70 shadow-xl shadow-amber-900/40', bar: 'bg-gradient-to-r from-yellow-400 to-amber-500', badge: 'text-yellow-300 bg-yellow-500/20 border-yellow-400/60' }
];

function toMinutes(hhmm) {
  if (!hhmm || !hhmm.includes(':')) return 0;
  const [h, m] = hhmm.split(':').map(Number);
  return h * 60 + m;
}

function formatCountdown(mins) {
  if (mins <= 0) return 'меньше минуты';
  const h = Math.floor(mins / 60);
  const m = mins % 60;
  if (h > 0 && m > 0) return `${h} ч ${m} мин`;
  if (h > 0) return `${h} ч`;
  return `${m} мин`;
}

function getCrimeaTime() {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Europe/Moscow',
    year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', hour12: false
  }).formatToParts(new Date());
  const m = Object.fromEntries(parts.map(p => [p.type, p.value]));
  const hh = Number(m.hour === '24' ? '0' : m.hour);
  const mm = Number(m.minute);
  return { dateStr: `${m.year}-${m.month}-${m.day}`, nowMin: hh * 60 + mm };
}

function getToolInfo(days = 0) {
  let idx = 0;
  for (let i = 0; i < CONSTRUCTION_TOOLS.length; i++) {
    if (days >= CONSTRUCTION_TOOLS[i].minDays) idx = i;
  }
  const current = CONSTRUCTION_TOOLS[idx];
  const next = CONSTRUCTION_TOOLS[idx + 1] || null;
  const daysIntoStage = next ? days - current.minDays : 14;
  const progressPct = next ? Math.min(100, Math.round((daysIntoStage / 14) * 100)) : 100;
  const daysLeft = next ? Math.max(0, next.minDays - days) : 0;
  return { current, next, daysIntoStage, progressPct, daysLeft, level: idx + 1 };
}

function LessonTypeBadge({ type }) {
  if (!type) return null;
  const u = type.toUpperCase();
  let cls = 'bg-slate-700/40 text-slate-300 border-slate-600/40';
  if (u.includes('ПЗ')) cls = 'bg-emerald-500/20 text-emerald-400 border-emerald-500/40';
  else if (u.includes('ЛК')) cls = 'bg-amber-500/20 text-amber-300 border-amber-500/40';
  else if (u.includes('ЛР')) cls = 'bg-sky-500/20 text-sky-300 border-sky-500/40';
  return <span className={`px-1.5 py-0.5 rounded-md text-[10px] font-extrabold border shrink-0 ${cls}`}>{type}</span>;
}

function SubgroupBadge({ subgroup }) {
  if (!subgroup || subgroup === 0) return null;
  return (
    <span className="px-1.5 py-0.5 rounded-md text-[10px] font-bold bg-sky-500/20 text-sky-300 border border-sky-500/35 shrink-0">
      {subgroup} ПГ
    </span>
  );
}

export default function App() {
  const [activeTab, setActiveTab] = useState('home');
  const TAB_ORDER = ['home', 'journal', 'schedule', 'knowledge', 'profile'];
  const [tabDir, setTabDir] = useState('right');
  const [touchStart, setTouchStart] = useState(null);

  const switchTab = (nextTab) => {
    if (nextTab === activeTab) return;
    const curIdx = TAB_ORDER.indexOf(activeTab);
    const nextIdx = TAB_ORDER.indexOf(nextTab);
    setTabDir(nextIdx >= curIdx ? 'right' : 'left');
    setActiveTab(nextTab);
  };

  const handleTouchStart = (e) => {
    if (e.touches.length !== 1) return;
    setTouchStart({ x: e.touches[0].clientX, y: e.touches[0].clientY });
  };

  const handleTouchEnd = (e) => {
    if (!touchStart || e.changedTouches.length !== 1) return;
    const dx = e.changedTouches[0].clientX - touchStart.x;
    const dy = e.changedTouches[0].clientY - touchStart.y;
    setTouchStart(null);
    if (Math.abs(dx) < 60 || Math.abs(dx) < Math.abs(dy) * 1.5) return;
    const curIdx = TAB_ORDER.indexOf(activeTab);
    if (dx < 0 && curIdx < TAB_ORDER.length - 1) switchTab(TAB_ORDER[curIdx + 1]);
    if (dx > 0 && curIdx > 0) switchTab(TAB_ORDER[curIdx - 1]);
  };

  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [toast, setToast] = useState(null);

  const [user, setUser] = useState(null);
  const [authAccess, setAuthAccess] = useState('loading');
  const [pendingRequest, setPendingRequest] = useState(null);
  const [editingPendingFio, setEditingPendingFio] = useState(false);
  const [showGuestFioModal, setShowGuestFioModal] = useState(false);
  const [groupName, setGroupName] = useState("С(ПГС)-б-о 261 АСиА");

  const [showLoginModal, setShowLoginModal] = useState(false);
  const [adminPasswordInput, setAdminPasswordInput] = useState('');
  const [loginLoading, setLoginLoading] = useState(false);

  const [fioInput, setFioInput] = useState('');
  const [fioSaving, setFioSaving] = useState(false);
  const [showEditMyNameModal, setShowEditMyNameModal] = useState(false);
  const [myNewName, setMyNewName] = useState('');

  const [selectedDate, setSelectedDate] = useState(() => getCrimeaTime().dateStr);
  const [scheduleItems, setScheduleItems] = useState([]);
  const [subjects, setSubjects] = useState([]);
  const [kfuSyncing, setKfuSyncing] = useState(false);

  const [journalView, setJournalView] = useState('table');
  const [journalData, setJournalData] = useState({ pairs: [] });
  const [absenceThreshold, setAbsenceThreshold] = useState(5);
  const [statsData, setStatsData] = useState({ stats: [] });
  const [allUsers, setAllUsers] = useState([]);
  const [guestsList, setGuestsList] = useState([]);
  const [authRequests, setAuthRequests] = useState([]);
  const [linkTargetMap, setLinkTargetMap] = useState({});

  const [myAudit, setMyAudit] = useState(null);
  const [showToolsModal, setShowToolsModal] = useState(false);
  const [nowTime, setNowTime] = useState(() => new Date());
  const [liquidGlass, setLiquidGlass] = useState(() => {
    const saved = localStorage.getItem('pgs_liquid_glass');
    return saved === null ? true : saved === 'true';
  });

  useEffect(() => {
    document.body.classList.toggle('liquid-glass', liquidGlass);
    localStorage.setItem('pgs_liquid_glass', String(liquidGlass));
  }, [liquidGlass]);

  useEffect(() => {
    const timer = setInterval(() => setNowTime(new Date()), 30000);
    return () => clearInterval(timer);
  }, []);

  const [auditScope, setAuditScope] = useState('mine');
  const [selectedWeekday, setSelectedWeekday] = useState(null);
  const [selectedAuditSubject, setSelectedAuditSubject] = useState(null);

  const [showAddStudentModal, setShowAddStudentModal] = useState(false);
  const [newStudentFio, setNewStudentFio] = useState('');
  const [showImportModal, setShowImportModal] = useState(false);
  const [importLines, setImportLines] = useState('');
  const [showUsernamesModal, setShowUsernamesModal] = useState(false);
  const [managingStudent, setManagingStudent] = useState(null);
  const [editStudentFio, setEditStudentFio] = useState('');
  const [deputyHours, setDeputyHours] = useState(24);

  const [materials, setMaterials] = useState([]);
  const [selectedCategory, setSelectedCategory] = useState("Все");
  const [selectedSubjectFilter, setSelectedSubjectFilter] = useState("all");
  const [searchQuery, setSearchQuery] = useState("");

  const [showScheduleModal, setShowScheduleModal] = useState(false);
  const [editingSchedule, setEditingSchedule] = useState(null);
  const [scheduleForm, setScheduleForm] = useState({
    subject_id: '', date: getCrimeaTime().dateStr,
    time_start: '08:30', time_end: '10:00', room: '', lesson_type: 'ПЗ', subgroup: 0, homework_text: '', notify: true
  });

  const [showMaterialModal, setShowMaterialModal] = useState(false);
  const [materialForm, setMaterialForm] = useState({
    title_prefix: '', category: 'Конспект', subject_id: '', schedule_id: '', notify: true, files: []
  });
  const [uploading, setUploading] = useState(false);

  const showToast = (message, type = 'info') => {
    setToast({ message, type });
    setTimeout(() => setToast(null), 3500);
  };

  const effRole = user?.effective_role || user?.role || 'student';
  const isAdmin = effRole === 'admin';
  const canEditAttendance = effRole === 'admin' || effRole === 'deputy';
  const isGuest = effRole === 'guest' || authAccess === 'guest';
  const isBlocked = effRole === 'blocked' || authAccess === 'blocked';

  useEffect(() => {
    initTelegram();
    loadInitialData();
  }, []);

  const loadInitialData = async () => {
    try {
      setLoading(true);
      const [cfg, meData] = await Promise.all([
        api.getConfig().catch(() => ({ group_name: "С(ПГС)-б-о 261 АСиА" })),
        api.getMe().catch(() => ({ access: 'no_telegram', user: null }))
      ]);
      if (cfg?.group_name) setGroupName(cfg.group_name);
      const acc = meData?.access || (meData?.user ? (meData.user.is_blocked ? 'blocked' : meData.user.is_guest ? 'guest' : 'approved') : 'no_telegram');
      setAuthAccess(acc);
      setPendingRequest(meData?.request || null);
      setUser(meData?.user || null);

      if (acc === 'approved' || acc === 'guest') {
        const todayStr = getCrimeaTime().dateStr;
        const [subjData] = await Promise.all([
          api.getSubjects().catch(() => []),
          loadSchedule(todayStr),
          loadMyAudit()
        ]);
        setSubjects(subjData || []);
        const r = meData?.user?.effective_role || meData?.user?.role;
        if (r === 'admin' || r === 'deputy') {
          await Promise.all([loadJournal(todayStr), loadAdminExtras(r === 'admin')]);
        }
      }
    } catch {
      showToast('Ошибка загрузки данных', 'error');
    } finally {
      setLoading(false);
    }
  };

  const loadAdminExtras = async (fullAdmin = isAdmin) => {
    try {
      const users = await api.getUsers(true);
      setAllUsers(users || []);
      if (fullAdmin) {
        const [reqs, guests] = await Promise.all([
          api.getAuthRequests().catch(() => []),
          api.getGuests().catch(() => [])
        ]);
        setAuthRequests(reqs || []);
        setGuestsList(guests || []);
      }
    } catch {}
  };

  useEffect(() => {
    if (!isAdmin || authAccess !== 'approved') return;
    const id = setInterval(() => {
      loadAdminExtras(true);
    }, 20000);
    return () => clearInterval(id);
  }, [isAdmin, authAccess]);

  const loadSchedule = async (d) => {
    try { setScheduleItems((await api.getSchedule(d)).items || []); } catch {}
  };
  const loadJournal = async (d) => {
    try { setJournalData(await api.getJournal({ date: d })); } catch {}
  };
  const loadStats = async (t = absenceThreshold) => {
    try { setStatsData(await api.getAttendanceStats(t)); } catch {}
  };
  const loadMyAudit = async () => {
    try { setMyAudit(await api.getMyAudit()); } catch {}
  };
  const loadMaterials = async () => {
    try { setMaterials((await api.getMaterials()) || []); } catch {}
  };

  const handleRefresh = async () => {
    setRefreshing(true);
    try {
      const meData = await api.getMe().catch(() => null);
      const acc = meData?.access || (meData?.user ? (meData.user.is_blocked ? 'blocked' : meData.user.is_guest ? 'guest' : 'approved') : 'no_telegram');
      setAuthAccess(acc);
      setPendingRequest(meData?.request || null);
      setUser(meData?.user || null);
      if (acc === 'approved' || acc === 'guest') {
        const r = meData?.user?.effective_role || meData?.user?.role;
        const subjData = await api.getSubjects().catch(() => null);
        if (subjData) setSubjects(subjData);
        await Promise.all([loadSchedule(selectedDate), loadMyAudit()]);
        if (r === 'admin' || r === 'deputy') {
          await loadJournal(selectedDate);
          if (journalView === 'stats') await loadStats(absenceThreshold);
          await loadAdminExtras(r === 'admin');
        }
        if (activeTab === 'knowledge') await loadMaterials();
      }
      showToast('Данные обновлены', 'success');
    } catch {
      showToast('Не удалось обновить', 'error');
    } finally {
      setRefreshing(false);
    }
  };

  useEffect(() => {
    if (!user || (authAccess !== 'approved' && authAccess !== 'guest')) return;
    if (activeTab === 'home') {
      loadSchedule(selectedDate);
      loadMyAudit();
      if (canEditAttendance) loadJournal(selectedDate);
    } else if (activeTab === 'schedule') {
      loadSchedule(selectedDate);
    } else if (activeTab === 'journal') {
      if (canEditAttendance) {
        if (journalView === 'table') loadJournal(selectedDate);
        else if (journalView === 'stats') loadStats(absenceThreshold);
        else if (journalView === 'audit') loadMyAudit();
        else loadAdminExtras(isAdmin);
      } else {
        loadMyAudit();
      }
    } else if (activeTab === 'knowledge') {
      loadMaterials();
    } else if (activeTab === 'profile') {
      loadMyAudit();
      if (isAdmin) loadAdminExtras(true);
    }
  }, [activeTab, selectedDate, journalView, effRole, authAccess]);

  const handleSaveProfile = async (e) => {
    e.preventDefault();
    if (fioInput.trim().length < 2) return;
    try {
      setFioSaving(true);
      const res = await api.setProfile(fioInput.trim());
      if (res.status === 'matched') {
        setUser(res.user);
        setAuthAccess('approved');
        setPendingRequest(null);
        setEditingPendingFio(false);
        setShowGuestFioModal(false);
        showToast(res.message || '✅ Добро пожаловать!', 'success');
        await loadInitialData();
      } else if (res.status === 'pending') {
        setPendingRequest(res.request || { entered_fio: fioInput.trim() });
        if (authAccess !== 'guest') setAuthAccess('pending');
        setEditingPendingFio(false);
        setShowGuestFioModal(false);
        showToast('⏳ Заявка отправлена старосте', 'info');
      }
    } catch (err) {
      showToast(err.message || 'Ошибка проверки ФИО', 'error');
    } finally {
      setFioSaving(false);
    }
  };

  const handleRequestGuest = async () => {
    try {
      setFioSaving(true);
      const res = await api.requestGuestAccess();
      if (res.status === 'already_allowed' && res.user) {
        setUser(res.user);
        setAuthAccess(res.user.is_guest ? 'guest' : 'approved');
        await loadInitialData();
      } else {
        setPendingRequest(res.request || { entered_fio: 'Запрос гостевого доступа' });
        setAuthAccess('pending');
        setEditingPendingFio(false);
        showToast('⏳ Запрос гостевого доступа отправлен старосте');
      }
    } catch (err) {
      showToast(err.message || 'Ошибка', 'error');
    } finally {
      setFioSaving(false);
    }
  };

  const handleUpdateMyName = async (e) => {
    e.preventDefault();
    if (!myNewName.trim()) return;
    try {
      const res = await api.setProfile(myNewName.trim());
      setUser(res.user);
      setShowEditMyNameModal(false);
      showToast('✅ Имя обновлено', 'success');
    } catch (err) {
      showToast(err.message || 'Ошибка', 'error');
    }
  };

  const handleAdminLogin = async (e) => {
    e.preventDefault();
    try {
      setLoginLoading(true);
      const res = await api.adminLogin(adminPasswordInput.trim());
      setUser(res.user);
      setAuthAccess('approved');
      setShowLoginModal(false);
      setAdminPasswordInput('');
      showToast('👑 Режим старосты включён', 'success');
      await loadInitialData();
    } catch (err) {
      showToast(err.message || 'Неверный пароль', 'error');
    } finally {
      setLoginLoading(false);
    }
  };

  const handleAdminLogout = async () => {
    try {
      const res = await api.adminLogout();
      setUser(res.user);
      showToast('🔒 Режим старосты выключен');
      await loadMyAudit();
    } catch {
      showToast('Ошибка выхода', 'error');
    }
  };

  const handleQuickAttendance = async (scheduleId, statusKey) => {
    if (isGuest) return showToast('В режиме гостя отметки недоступны', 'warning');
    try {
      await api.quickAttendance(scheduleId, statusKey);
      setScheduleItems(prev => prev.map(item => item.id === scheduleId ? { ...item, my_status: statusKey } : item));
      if (canEditAttendance) await loadJournal(selectedDate);
      await loadMyAudit();
      showToast(`Отметка: ${ATTENDANCE_CONFIG[statusKey]?.label}`, 'success');
    } catch (err) {
      showToast(err.message || 'Отметка заблокирована старостой', 'error');
    }
  };

  const handleJournalStatusChange = async (scheduleId, userId, newStatus, newLocked = null) => {
    if (!canEditAttendance) return;
    try {
      const payload = [{ schedule_id: scheduleId, user_id: userId, status: newStatus }];
      if (newLocked !== null) payload[0].is_locked = newLocked;
      await api.updateJournal(payload);

      setJournalData(prev => ({
        ...prev,
        pairs: (prev.pairs || []).map(p =>
          p.schedule_id === scheduleId
            ? {
                ...p,
                students: p.students.map(s =>
                  s.user_id === userId
                    ? { ...s, status: newStatus, is_locked: newLocked !== null ? newLocked : s.is_locked }
                    : s
                )
              }
            : p
        )
      }));
      showToast(newLocked === true ? '🔒 Отметка зафиксирована' : newLocked === false ? '🔓 Замок снят' : 'Отметка сохранена', 'success');
    } catch {
      showToast('Ошибка сохранения', 'error');
    }
  };

  const handleAddManualStudent = async (e) => {
    e.preventDefault();
    if (!newStudentFio.trim()) return;
    try {
      await api.addManualStudent(newStudentFio.trim());
      setNewStudentFio('');
      setShowAddStudentModal(false);
      showToast('✅ Студент добавлен', 'success');
      await Promise.all([loadJournal(selectedDate), loadAdminExtras(true)]);
    } catch (err) {
      showToast(err.message || 'Ошибка', 'error');
    }
  };

  const handleBulkImport = async (e) => {
    e.preventDefault();
    if (!importLines.trim()) return;
    try {
      const res = await api.importStudents(importLines);
      setImportLines('');
      setShowImportModal(false);
      showToast(`✅ Добавлено: ${res.added}`, 'success');
      await Promise.all([loadJournal(selectedDate), loadAdminExtras(true)]);
    } catch (err) {
      showToast(err.message || 'Ошибка', 'error');
    }
  };

  const handleUpdateManagedStudent = async (payload) => {
    if (!managingStudent) return;
    try {
      await api.updateStudent(managingStudent.user_id || managingStudent.id, payload);
      showToast('✅ Сохранено', 'success');
      setManagingStudent(null);
      await Promise.all([loadJournal(selectedDate), loadAdminExtras(true)]);
    } catch (err) {
      showToast(err.message || 'Ошибка', 'error');
    }
  };

  const handleDeleteManagedStudent = async () => {
    if (!managingStudent || !window.confirm(`Удалить ${managingStudent.full_name}?`)) return;
    try {
      await api.deleteUser(managingStudent.user_id || managingStudent.id);
      showToast('Удалён');
      setManagingStudent(null);
      await Promise.all([loadJournal(selectedDate), loadAdminExtras(true)]);
    } catch (err) {
      showToast(err.message || 'Ошибка', 'error');
    }
  };

  const handleResolveRequest = async (reqId, action, targetId = null, fio = null) => {
    try {
      await api.resolveAuthRequest(reqId, { action, target_user_id: targetId, full_name: fio });
      showToast('✅ Заявка обработана', 'success');
      await Promise.all([loadAdminExtras(true), loadJournal(selectedDate)]);
    } catch (err) {
      showToast(err.message || 'Ошибка', 'error');
    }
  };

  const handleToggleGuestBlock = async (guest) => {
    try {
      const nextBlocked = !guest.is_blocked;
      await api.updateStudent(guest.id, { is_blocked: nextBlocked });
      showToast(nextBlocked ? `🚫 ${guest.full_name} заблокирован` : `✅ ${guest.full_name} снова в режиме гостя`, nextBlocked ? 'info' : 'success');
      await loadAdminExtras(true);
    } catch (err) {
      showToast(err.message || 'Ошибка', 'error');
    }
  };

  const handleDeleteGuest = async (guest) => {
    if (!window.confirm(`Полностью удалить ${guest.full_name} из списка гостей?`)) return;
    try {
      await api.deleteUser(guest.id);
      showToast(`Гость ${guest.full_name} удалён из списка`);
      await loadAdminExtras(true);
    } catch (err) {
      showToast(err.message || 'Ошибка', 'error');
    }
  };

  const handleKfuSync = async () => {
    if (kfuSyncing) return;
    setKfuSyncing(true);
    try {
      const res = await api.syncKfuSchedule();
      showToast(`✅ КФУ: ${res.total} пар`, 'success');
      await loadSchedule(selectedDate);
    } catch (err) {
      showToast(err.message || 'Ошибка cfuv.ru', 'error');
    } finally {
      setKfuSyncing(false);
    }
  };

  const handleSaveSchedule = async (e) => {
    e.preventDefault();
    try {
      if (editingSchedule) await api.updateSchedule(editingSchedule.id, scheduleForm);
      else await api.createSchedule(scheduleForm);
      setShowScheduleModal(false);
      setEditingSchedule(null);
      showToast('✅ Сохранено', 'success');
      await loadSchedule(selectedDate);
    } catch (err) {
      showToast(err.message || 'Ошибка', 'error');
    }
  };

  const handleUploadMaterialsBatch = async (e) => {
    e.preventDefault();
    if (!materialForm.files?.length) return showToast('Выберите файлы', 'warning');
    try {
      setUploading(true);
      const fd = new FormData();
      Array.from(materialForm.files).forEach(f => fd.append('files', f));
      fd.append('title_prefix', materialForm.title_prefix || '');
      fd.append('category', materialForm.category);
      fd.append('subject_id', materialForm.subject_id);
      if (materialForm.schedule_id) fd.append('schedule_id', materialForm.schedule_id);
      fd.append('notify', materialForm.notify ? 'true' : 'false');
      const res = await api.uploadMaterialsBatch(fd);
      showToast(`✅ Загружено файлов: ${res.count}`, 'success');
      setShowMaterialModal(false);
      setMaterialForm({ title_prefix: '', category: 'Конспект', subject_id: '', schedule_id: '', notify: true, files: [] });
      await loadMaterials();
    } catch (err) {
      showToast(err.message || 'Ошибка загрузки', 'error');
    } finally {
      setUploading(false);
    }
  };

  const currentPairInfo = useMemo(() => {
    if (!scheduleItems?.length) return { item: null, badge: 'Пар на сегодня нет', status: 'empty' };
    const { dateStr: todayLocal, nowMin } = getCrimeaTime();
    if (selectedDate !== todayLocal) {
      return { item: scheduleItems[0], badge: `Расписание на ${selectedDate}`, status: 'other' };
    }
    const running = scheduleItems.find(p => nowMin >= toMinutes(p.time_start) && nowMin <= toMinutes(p.time_end));
    if (running) {
      const left = toMinutes(running.time_end) - nowMin;
      return { item: running, badge: `🟢 Идёт сейчас • ост. ${formatCountdown(left)}`, status: 'live' };
    }
    const upcoming = scheduleItems.find(p => toMinutes(p.time_start) > nowMin);
    if (upcoming) {
      const wait = toMinutes(upcoming.time_start) - nowMin;
      return { item: upcoming, badge: `⏳ Через ${formatCountdown(wait)}`, status: 'upcoming' };
    }
    return { item: null, badge: '✅ На сегодня пары закончились', status: 'done' };
  }, [scheduleItems, nowTime, selectedDate]);

  const currentPair = currentPairInfo.item;
  const currentPairCounters = useMemo(() => {
    const counts = { present: 0, late: 0, absent: 0, unknown: 0 };
    if (!currentPair || !journalData?.pairs) return counts;
    const pair = journalData.pairs.find(p => p.schedule_id === currentPair.id);
    pair?.students?.forEach(s => { counts[s.status] !== undefined ? counts[s.status]++ : counts.unknown++; });
    return counts;
  }, [currentPair, journalData]);

  const filteredMaterials = useMemo(() => materials.filter(m =>
    (selectedCategory === "Все" || m.category === selectedCategory) &&
    (selectedSubjectFilter === "all" || String(m.subject_id) === String(selectedSubjectFilter)) &&
    (!searchQuery || m.title.toLowerCase().includes(searchQuery.toLowerCase()) || m.subject_name.toLowerCase().includes(searchQuery.toLowerCase()))
  ), [materials, selectedCategory, selectedSubjectFilter, searchQuery]);

  const inactiveRoster = allUsers.filter(u => !u.is_active && !u.is_blocked);
  const blockedUsers = allUsers.filter(u => u.is_blocked);
  const activeRoster = allUsers.filter(u => !u.is_blocked);
  const activeGuestsCount = guestsList.filter(g => !g.is_blocked).length;

  const renderAdminRequestsAndGuests = () => {
    if (!isAdmin) return null;
    return (
      <div className="space-y-4">
        <div className="glass-panel rounded-2xl p-4 border border-indigo-500/25 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-bold text-white flex items-center gap-2">
              <Bell className="w-4 h-4 text-indigo-400" /> Входящие заявки ({authRequests.length})
            </h3>
            {authRequests.length > 0 && (
              <span className="px-2 py-0.5 rounded-full bg-rose-500/20 text-rose-300 border border-rose-500/30 text-[10px] font-bold">
                Требует решения
              </span>
            )}
          </div>
          {authRequests.length === 0 ? (
            <p className="text-xs text-slate-400">Новых заявок на вход нет</p>
          ) : authRequests.map(req => (
            <div key={req.id} className="p-3 rounded-xl bg-slate-900/75 border border-slate-800 space-y-2.5 text-xs">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <p className="font-bold text-white truncate">{req.tg_name || 'Пользователь Telegram'}</p>
                  <p className="text-[11px] text-slate-300 mt-0.5">Ввёл: <b className="text-indigo-200">{req.entered_fio}</b></p>
                </div>
                <span className="text-indigo-400 font-semibold shrink-0">
                  {req.username ? `@${req.username}` : `ID ${req.telegram_id}`}
                </span>
              </div>

              <div className="grid grid-cols-2 gap-1.5">
                <button
                  onClick={() => handleResolveRequest(req.id, 'guest')}
                  className="py-2 rounded-lg bg-amber-600/25 text-amber-200 border border-amber-500/40 font-bold flex items-center justify-center gap-1"
                >
                  <Eye className="w-3.5 h-3.5" /> Разрешить гостя
                </button>
                <button
                  onClick={() => handleResolveRequest(req.id, 'block')}
                  className="py-2 rounded-lg bg-rose-600/80 text-white font-bold flex items-center justify-center gap-1"
                >
                  <Ban className="w-3.5 h-3.5" /> Заблокировать
                </button>
              </div>

              <div className="pt-2 border-t border-white/5 space-y-1.5">
                <select
                  value={linkTargetMap[req.id] || ''}
                  onChange={(e) => setLinkTargetMap({ ...linkTargetMap, [req.id]: Number(e.target.value) })}
                  className="w-full bg-slate-950 border border-slate-700 rounded-lg p-2 text-white"
                >
                  <option value="">-- Привязать к одногруппнику из списка --</option>
                  {inactiveRoster.map(u => <option key={u.id} value={u.id}>{u.full_name}</option>)}
                </select>
                <div className="grid grid-cols-2 gap-1.5">
                  <button
                    disabled={!linkTargetMap[req.id]}
                    onClick={() => handleResolveRequest(req.id, 'approve_link', linkTargetMap[req.id])}
                    className="py-1.5 rounded-lg bg-emerald-600 disabled:opacity-40 text-white font-bold"
                  >
                    Привязать
                  </button>
                  <button
                    onClick={() => handleResolveRequest(req.id, 'approve_new', null, req.entered_fio)}
                    className="py-1.5 rounded-lg bg-indigo-600 text-white font-bold"
                  >
                    Добавить в группу
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>

        {/* Полный список всех, кто когда-либо входил в режим гостя (активные + заблокированные) */}
        <div className="glass-panel rounded-2xl p-4 border border-amber-500/25 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-sm font-bold text-amber-200 flex items-center gap-2">
              <Eye className="w-4 h-4 text-amber-400" /> История гостей ({guestsList.length})
            </h3>
            <span className="text-[10px] text-slate-400">
              Активных: <b className="text-amber-300">{activeGuestsCount}</b> • В ЧС: <b className="text-rose-300">{guestsList.length - activeGuestsCount}</b>
            </span>
          </div>
          {guestsList.length === 0 ? (
            <p className="text-xs text-slate-400">В режим гостя ещё никто не входил</p>
          ) : guestsList.map((g, idx) => (
            <div
              key={g.id}
              className={`flex items-center justify-between gap-2 p-2.5 rounded-xl border text-xs ${
                g.is_blocked
                  ? 'bg-rose-950/20 border-rose-500/30'
                  : 'bg-slate-900/70 border-slate-800'
              }`}
            >
              <div className="min-w-0">
                <div className="flex items-center gap-1.5">
                  <p className="font-bold text-white truncate">{idx + 1}. {g.full_name}</p>
                  <span
                    className={`px-1.5 py-0.5 rounded-md text-[9px] font-bold shrink-0 ${
                      g.is_blocked
                        ? 'bg-rose-500/20 text-rose-300 border border-rose-500/30'
                        : 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/30'
                    }`}
                  >
                    {g.is_blocked ? '🚫 Заблокирован' : '👁 Допущен'}
                  </span>
                </div>
                <span className="text-[11px] text-slate-400 block mt-0.5">
                  {g.username ? `@${g.username}` : `ID ${g.telegram_id}`}
                </span>
              </div>
              <div className="flex items-center gap-1.5 shrink-0">
                <button
                  onClick={() => handleToggleGuestBlock(g)}
                  className={`px-2.5 py-1.5 rounded-lg font-semibold border ${
                    g.is_blocked
                      ? 'bg-emerald-600/25 text-emerald-300 border-emerald-500/35'
                      : 'bg-rose-600/25 text-rose-300 border-rose-500/35'
                  }`}
                >
                  {g.is_blocked ? 'Разблокировать' : 'Заблокировать'}
                </button>
                <button
                  onClick={() => handleDeleteGuest(g)}
                  className="p-1.5 rounded-lg bg-slate-800 text-slate-400 hover:text-rose-400 border border-slate-700"
                  title="Удалить из истории"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          ))}
        </div>

        <div className="glass-panel rounded-2xl p-4 border border-rose-500/20 space-y-3">
          <h3 className="text-sm font-bold text-rose-300 flex items-center gap-2">
            <Ban className="w-4 h-4" /> Общий чёрный список ({blockedUsers.length})
          </h3>
          {blockedUsers.length === 0 ? (
            <p className="text-xs text-slate-400">Пусто</p>
          ) : blockedUsers.map(bu => (
            <div key={bu.id} className="flex items-center justify-between gap-2 p-2.5 rounded-xl bg-slate-900/60 border border-slate-800 text-xs">
              <div className="min-w-0">
                <p className="font-bold text-white truncate">{bu.full_name}</p>
                <span className="text-slate-400">{bu.username ? `@${bu.username}` : `ID ${bu.telegram_id}`}</span>
              </div>
              <div className="flex items-center gap-1.5 shrink-0">
                <button
                  onClick={async () => { await api.updateStudent(bu.id, { is_blocked: false }); showToast('✅ Разблокирован', 'success'); loadAdminExtras(true); }}
                  className="px-2.5 py-1 rounded-lg bg-emerald-600/20 text-emerald-300 font-semibold"
                >
                  Разблокировать
                </button>
                <button
                  onClick={async () => { if (window.confirm(`Удалить ${bu.full_name}?`)) { await api.deleteUser(bu.id); loadAdminExtras(true); } }}
                  className="p-1.5 rounded-lg bg-slate-800 text-slate-400 hover:text-rose-400"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          ))}
        </div>
      </div>
    );
  };

  const renderAuditSection = () => {
    if (isGuest) {
      return (
        <div className="glass-panel rounded-2xl p-6 text-center space-y-2 text-slate-400 text-xs">
          <Eye className="w-8 h-8 mx-auto text-amber-400" />
          <p className="font-semibold text-white text-sm">Вы в режиме гостя</p>
          <p>Детальный аудит доступен только студентам группы {groupName}.</p>
        </div>
      );
    }
    if (!myAudit) return null;
    const s = myAudit.summary;
    const tot = Math.max(s.total, 1);
    const p1 = (s.present / tot) * 100;
    const p2 = p1 + (s.late / tot) * 100;
    const p3 = p2 + (s.absent / tot) * 100;
    const donutBg = s.total === 0 ? '#1e293b' : `conic-gradient(#10b981 0% ${p1}%, #f59e0b ${p1}% ${p2}%, #f43f5e ${p2}% ${p3}%, #0ea5e9 ${p3}% 100%)`;
    const buckets = myAudit.distribution_buckets || [0, 0, 0, 0];
    const maxBucket = Math.max(...buckets, 1);
    const myBucketIdx = s.percent < 25 ? 0 : s.percent < 50 ? 1 : s.percent < 75 ? 2 : 3;

    return (
      <div className="space-y-4">
        {(() => {
          const days = s.streak_days || 0;
          const tool = getToolInfo(days);
          return (
            <button
              onClick={() => setShowToolsModal(true)}
              className={`w-full text-left rounded-2xl p-4 border bg-gradient-to-br ${tool.current.glow} transition-all active:scale-[0.99] space-y-3`}
            >
              <div className="flex items-center justify-between gap-3">
                <div className="flex items-center gap-3">
                  <div className="w-12 h-12 rounded-2xl bg-slate-950/60 border border-white/10 flex items-center justify-center text-2xl shadow-inner">
                    {tool.current.icon}
                  </div>
                  <div>
                    <div className="flex items-center gap-1.5">
                      <span className="text-[10px] font-bold uppercase tracking-wider text-slate-300">Ранг {tool.level}/6 • Серия {days} дн.</span>
                    </div>
                    <h4 className="text-base font-extrabold text-white">{tool.current.name}</h4>
                    <p className="text-[11px] text-slate-300/90">{tool.current.desc}</p>
                  </div>
                </div>
              </div>

              <div className="space-y-1">
                <div className="flex justify-between text-[10px] font-semibold text-slate-300">
                  <span>{tool.next ? `До «${tool.next.icon} ${tool.next.name}»` : 'Максимальный ранг открыт!'}</span>
                  <span>{tool.next ? `${tool.daysIntoStage} / 14 дн.` : '🏆 MAX'}</span>
                </div>
                <div className="w-full h-2 bg-slate-950/70 rounded-full overflow-hidden border border-white/5">
                  <div className={`h-full rounded-full transition-all duration-500 ${tool.current.bar}`} style={{ width: `${tool.progressPct}%` }} />
                </div>
                <span className="text-[10px] text-indigo-300/90 block text-right">Нажми, чтобы открыть всю коллекцию →</span>
              </div>
            </button>
          );
        })()}

        <div className="glass-panel rounded-2xl p-4 border border-indigo-500/20 space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-bold uppercase tracking-wider text-indigo-300 flex items-center gap-1.5">
              <BarChart3 className="w-4 h-4" /> Расширенный аудит посещаемости
            </h3>
            <span className="text-[11px] text-slate-400">Среднее группы: <b className="text-white">{s.group_avg_percent}%</b></span>
          </div>

          <div className="flex items-center gap-4">
            <div className="relative w-24 h-24 rounded-full flex items-center justify-center shrink-0" style={{ background: donutBg }}>
              <div className="w-16 h-16 rounded-full bg-[#0d1322] flex flex-col items-center justify-center">
                <span className="text-base font-extrabold text-white">{s.percent}%</span>
                <span className="text-[9px] text-slate-400">твоё</span>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-2 flex-1 text-xs">
              <div className="p-2 rounded-xl bg-emerald-500/10 border border-emerald-500/20"><span className="text-[10px] text-emerald-400 block">На парах</span><b className="text-white text-sm">{s.present}</b></div>
              <div className="p-2 rounded-xl bg-amber-500/10 border border-amber-500/20"><span className="text-[10px] text-amber-400 block">Опоздал</span><b className="text-white text-sm">{s.late}</b></div>
              <div className="p-2 rounded-xl bg-rose-500/10 border border-rose-500/20"><span className="text-[10px] text-rose-400 block">Пропусков</span><b className="text-white text-sm">{s.absent}</b></div>
              <div className="p-2 rounded-xl bg-sky-500/10 border border-sky-500/20"><span className="text-[10px] text-sky-400 block">Уважит.</span><b className="text-white text-sm">{s.excused}</b></div>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2 pt-2 border-t border-white/5 text-xs">
            <div className="p-2.5 rounded-xl bg-slate-900/60 flex items-center gap-2">
              <Flame className="w-4 h-4 text-orange-400 shrink-0" />
              <div><span className="text-[10px] text-slate-400 block">Серия без прогулов</span><b className="text-white">{s.streak} пар подряд</b></div>
            </div>
            <div className="p-2.5 rounded-xl bg-slate-900/60 flex items-center gap-2">
              <Award className="w-4 h-4 text-emerald-400 shrink-0" />
              <div><span className="text-[10px] text-slate-400 block">Рейтинг в группе</span><b className="text-white">Лучше {s.better_than_percent}%</b></div>
            </div>
          </div>
        </div>

        <div className="glass-panel rounded-2xl p-4 border border-white/5 space-y-3">
          <div className="flex justify-between items-center">
            <h4 className="text-xs font-bold uppercase tracking-wider text-slate-300">Позиция в группе по % посещаемости</h4>
            <span className="text-[10px] text-indigo-300 font-semibold">Ты в столбце {['0-25%', '25-50%', '50-75%', '75-100%'][myBucketIdx]}</span>
          </div>
          <div className="grid grid-cols-4 gap-2 h-28 items-end pt-2">
            {['0–25%', '25–50%', '50–75%', '75–100%'].map((lbl, idx) => {
              const hPct = Math.max(Math.round((buckets[idx] / maxBucket) * 100), 12);
              const isMine = idx === myBucketIdx;
              return (
                <div key={lbl} className="flex flex-col items-center gap-1 h-full justify-end">
                  <span className="text-[10px] text-slate-300 font-bold">{buckets[idx]} чел.</span>
                  <div className={`w-full rounded-t-xl transition-all ${isMine ? 'bg-indigo-500 shadow-lg shadow-indigo-500/30 border border-indigo-300/40' : 'bg-slate-800'}`} style={{ height: `${hPct}%` }} />
                  <span className={`text-[10px] ${isMine ? 'text-indigo-300 font-bold' : 'text-slate-400'}`}>{lbl}</span>
                </div>
              );
            })}
          </div>
        </div>

        <div className="glass-panel rounded-2xl p-4 border border-white/5 space-y-3">
          <div className="flex justify-between items-center">
            <h4 className="text-xs font-bold uppercase tracking-wider text-slate-300">Активность по дням недели</h4>
            <span className="text-[10px] text-slate-400">Нажмите на столбец</span>
          </div>
          <div className="grid grid-cols-6 gap-2 h-28 items-end pt-2">
            {(myAudit.by_weekday || []).map((w) => {
              const isSel = selectedWeekday?.day === w.day;
              return (
                <button
                  key={w.day}
                  onClick={() => setSelectedWeekday(w)}
                  className="flex flex-col items-center gap-1 h-full justify-end group"
                >
                  <span className="text-[9px] text-slate-400">{w.percent}%</span>
                  <div className={`w-full rounded-t-lg transition-all ${isSel ? 'bg-emerald-400' : 'bg-emerald-600/60 group-hover:bg-emerald-500'}`} style={{ height: `${Math.max(w.percent, 10)}%` }} />
                  <span className={`text-[10px] font-bold ${isSel ? 'text-emerald-300' : 'text-slate-400'}`}>{w.day}</span>
                </button>
              );
            })}
          </div>
          {selectedWeekday && (
            <div className="p-2.5 rounded-xl bg-slate-900/80 border border-emerald-500/30 text-xs flex justify-between text-slate-200">
              <span><b>{selectedWeekday.day}:</b> посещено {selectedWeekday.present} из {selectedWeekday.total}</span>
              <span className="text-rose-400">Пропусков: {selectedWeekday.absent}</span>
            </div>
          )}
        </div>

        <div className="glass-panel rounded-2xl p-4 border border-white/5 space-y-3">
          <div className="flex items-center justify-between">
            <h4 className="text-xs font-bold uppercase tracking-wider text-slate-300">По предметам</h4>
            <div className="flex bg-slate-900 rounded-lg p-0.5 text-[10px]">
              <button onClick={() => { setAuditScope('mine'); setSelectedAuditSubject(null); }} className={`px-2 py-1 rounded-md font-bold ${auditScope === 'mine' ? 'bg-indigo-600 text-white' : 'text-slate-400'}`}>Мои</button>
              <button onClick={() => { setAuditScope('group'); setSelectedAuditSubject(null); }} className={`px-2 py-1 rounded-md font-bold ${auditScope === 'group' ? 'bg-indigo-600 text-white' : 'text-slate-400'}`}>Вся группа</button>
            </div>
          </div>

          {(auditScope === 'mine' ? myAudit.by_subject : myAudit.group_by_subject)?.length > 0 ? (
            <div className="space-y-2.5">
              {(auditScope === 'mine' ? myAudit.by_subject : myAudit.group_by_subject).map(sub => (
                <button key={sub.subject} onClick={() => setSelectedAuditSubject(sub)} className="w-full text-left space-y-1">
                  <div className="flex justify-between text-xs">
                    <span className="text-slate-200 font-medium truncate pr-2">{sub.subject}</span>
                    <span className="font-bold text-indigo-300 shrink-0">{sub.percent}%</span>
                  </div>
                  <div className="w-full h-2 bg-slate-800 rounded-full overflow-hidden">
                    <div className={`h-full rounded-full ${sub.percent >= 80 ? 'bg-emerald-500' : sub.percent >= 50 ? 'bg-amber-500' : 'bg-rose-500'}`} style={{ width: `${sub.percent}%` }} />
                  </div>
                </button>
              ))}
              {selectedAuditSubject && (
                <div className="p-2.5 rounded-xl bg-slate-900/80 border border-indigo-500/30 text-[11px] text-slate-300">
                  <b>{selectedAuditSubject.subject}:</b> отметок {selectedAuditSubject.total} • посещаемость <b>{selectedAuditSubject.percent}%</b>
                  {selectedAuditSubject.absent !== undefined && ` (П: ${selectedAuditSubject.present}, О: ${selectedAuditSubject.late}, Н: ${selectedAuditSubject.absent})`}
                </div>
              )}
            </div>
          ) : (
            <p className="text-xs text-slate-400">Пока нет отметок по предметам</p>
          )}
        </div>
      </div>
    );
  };

  if (loading) {
    return (
      <div className="min-h-screen bg-[#080c15] flex flex-col items-center justify-center p-6 text-slate-300">
        <div className="w-12 h-12 border-4 border-indigo-500/20 border-t-indigo-500 rounded-full animate-spin mb-4" />
        <p className="text-sm font-medium">Загрузка {groupName}...</p>
      </div>
    );
  }

  if (isBlocked) {
    return (
      <div className="min-h-screen bg-[#080c15] flex flex-col items-center justify-center p-6 text-center text-slate-200 space-y-3">
        <Ban className="w-12 h-12 text-rose-500" />
        <h2 className="text-lg font-bold">Доступ заблокирован</h2>
        <p className="text-xs text-slate-400 max-w-xs">Староста ограничил доступ для вашего аккаунта в группе {groupName}.</p>
      </div>
    );
  }

  if (authAccess !== 'approved' && authAccess !== 'guest') {
    return (
      <div className="min-h-screen bg-[#080c15] text-slate-100 flex flex-col items-center justify-center p-5 select-none">
        <div className="w-full max-w-sm glass-panel rounded-3xl p-6 border border-indigo-500/30 space-y-5 shadow-2xl">
          <div className="flex flex-col items-center text-center space-y-2">
            <div className="w-14 h-14 rounded-2xl bg-indigo-600/20 border border-indigo-500/40 flex items-center justify-center text-indigo-300">
              {authAccess === 'pending' ? <Clock className="w-7 h-7 animate-pulse text-amber-400" /> : <Lock className="w-7 h-7" />}
            </div>
            <span className="text-[10px] font-bold uppercase tracking-wider text-indigo-400">{groupName}</span>
            <h1 className="text-lg font-extrabold text-white">
              {authAccess === 'no_telegram'
                ? 'Откройте через Telegram'
                : authAccess === 'pending'
                ? 'Ожидание решения старосты'
                : 'Проверка доступа'}
            </h1>
          </div>

          {authAccess === 'no_telegram' && (
            <p className="text-xs text-slate-300 text-center leading-relaxed">
              Приложение доступно только внутри Telegram через бота группы <b>{groupName}</b>.
            </p>
          )}

          {authAccess === 'unregistered' && (
            <div className="space-y-4">
              <p className="text-xs text-slate-300 text-center leading-relaxed">
                Введите ваши <b>Фамилию, Имя и Отчество</b> для проверки по списку группы. Если вас нет в списке, уведомление уйдёт старосте.
              </p>
              <form onSubmit={handleSaveProfile} className="space-y-3 text-xs">
                <input
                  type="text"
                  placeholder="Например: Иванов Иван Иванович"
                  value={fioInput}
                  onChange={(e) => setFioInput(e.target.value)}
                  required
                  autoFocus
                  className="w-full bg-slate-900 border border-slate-700 rounded-xl p-3 text-white"
                />
                <button
                  type="submit"
                  disabled={fioSaving}
                  className="w-full py-3 rounded-xl bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white font-bold"
                >
                  {fioSaving ? 'Проверка...' : 'Проверить ФИО и войти'}
                </button>
              </form>
              <div className="pt-2 border-t border-white/10 space-y-2 text-xs">
                <button
                  type="button"
                  disabled={fioSaving}
                  onClick={handleRequestGuest}
                  className="w-full py-2.5 rounded-xl bg-slate-800/80 hover:bg-slate-800 border border-slate-700 text-slate-200 font-semibold flex items-center justify-center gap-1.5"
                >
                  <Eye className="w-4 h-4 text-amber-400" /> Запросить гостевой доступ
                </button>
              </div>
            </div>
          )}

          {authAccess === 'pending' && (
            <div className="space-y-4 text-xs">
              <div className="p-3.5 rounded-2xl bg-amber-500/10 border border-amber-500/30 text-amber-100 space-y-1.5 text-center">
                <p className="font-semibold">Заявка отправлена старосте</p>
                {pendingRequest?.entered_fio && (
                  <p className="text-[11px] text-amber-200/80">Указано: <b>{pendingRequest.entered_fio}</b></p>
                )}
                <p className="text-[11px] text-slate-300 pt-1">
                  Без подтверждения старосты вход в бота и список группы закрыт. Как только староста разрешит гостевой режим или добавит вас — доступ откроется.
                </p>
              </div>

              <button
                type="button"
                onClick={handleRefresh}
                disabled={refreshing}
                className="w-full py-3 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white font-bold flex items-center justify-center gap-2"
              >
                <RefreshCw className={`w-4 h-4 ${refreshing ? 'animate-spin' : ''}`} /> Проверить статус
              </button>

              {!editingPendingFio ? (
                <button
                  type="button"
                  onClick={() => { setFioInput(''); setEditingPendingFio(true); }}
                  className="w-full py-2 rounded-xl bg-slate-800/70 text-slate-300 font-semibold"
                >
                  ✏️ Я из группы — ввести ФИО заново
                </button>
              ) : (
                <form onSubmit={handleSaveProfile} className="space-y-2 pt-2 border-t border-white/10">
                  <input
                    type="text"
                    placeholder="Фамилия Имя Отчество"
                    value={fioInput}
                    onChange={(e) => setFioInput(e.target.value)}
                    required
                    autoFocus
                    className="w-full bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-white"
                  />
                  <div className="flex gap-2">
                    <button type="button" onClick={() => setEditingPendingFio(false)} className="px-3 py-2 rounded-xl bg-slate-800 text-slate-300">Отмена</button>
                    <button type="submit" disabled={fioSaving} className="flex-1 py-2 rounded-xl bg-indigo-600 text-white font-bold">Отправить</button>
                  </div>
                </form>
              )}
            </div>
          )}

          {authAccess !== 'no_telegram' && (
            <div className="pt-2 border-t border-white/5 text-center">
              <button
                type="button"
                onClick={() => { setAdminPasswordInput(''); setShowLoginModal(true); }}
                className="text-[11px] text-slate-400 hover:text-indigo-300 inline-flex items-center gap-1"
              >
                <KeyRound className="w-3 h-3" /> Вход для старосты
              </button>
            </div>
          )}
        </div>

        {showLoginModal && (
          <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-md flex items-center justify-center p-4">
            <div className="glass-dropdown w-full max-w-sm rounded-2xl p-5 border border-indigo-500/30 space-y-4">
              <div className="flex justify-between items-center border-b border-white/10 pb-3">
                <h3 className="text-base font-bold text-white flex items-center gap-2"><ShieldCheck className="w-5 h-5 text-indigo-400" /> Вход для старосты</h3>
                <button onClick={() => setShowLoginModal(false)}><X className="w-5 h-5 text-slate-400" /></button>
              </div>
              <form onSubmit={handleAdminLogin} className="space-y-3 text-xs">
                <input type="password" placeholder="Пароль..." value={adminPasswordInput} onChange={(e) => setAdminPasswordInput(e.target.value)} required autoFocus className="w-full bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-white" />
                <div className="flex justify-end gap-2">
                  <button type="button" onClick={() => setShowLoginModal(false)} className="px-4 py-2 rounded-xl bg-slate-800 text-slate-300">Отмена</button>
                  <button type="submit" disabled={loginLoading} className="px-4 py-2 rounded-xl bg-indigo-600 text-white font-bold flex items-center gap-1"><Unlock className="w-3.5 h-3.5" /> Войти</button>
                </div>
              </form>
            </div>
          </div>
        )}

        {toast && (
          <div className="fixed top-6 left-1/2 -translate-x-1/2 z-50 px-4 py-2.5 rounded-2xl glass-dropdown shadow-2xl border border-white/20 text-xs font-semibold text-white flex items-center gap-2">
            <Sparkles className="w-4 h-4 text-indigo-400" /><span>{toast.message}</span>
          </div>
        )}
      </div>
    );
  }

  const roleLabel = effRole === 'admin' ? '👑 Староста' : effRole === 'deputy' ? '🛡 Зам. старосты' : effRole === 'guest' ? '👁 Гость' : '🎓 Студент';

  return (
    <div className="min-h-screen bg-[#080c15] text-slate-100 flex flex-col pb-24 select-none">
      {isGuest && (
        <div className="bg-amber-950/70 border-b border-amber-700/40 px-4 py-2 text-[11px] flex items-center justify-between text-amber-200">
          <span className="flex items-center gap-1.5"><Eye className="w-3.5 h-3.5" /> Режим гостя (только просмотр)</span>
          <button onClick={() => { setFioInput(''); setShowGuestFioModal(true); }} className="underline font-semibold">Ввести ФИО</button>
        </div>
      )}

      <header className="sticky top-0 z-30 px-4 py-3 glass-panel border-b border-white/5 backdrop-blur-xl">
        <div className="flex items-center justify-between">
          <div>
            <span className="text-[10px] font-semibold tracking-wider text-indigo-400 uppercase flex items-center gap-1">
              <Building className="w-3 h-3" /> АСиА • Кафедра ПГС
            </span>
            <h1 className="text-sm font-bold text-white tracking-tight">{groupName}</h1>
          </div>

          <div className="flex items-center gap-1.5">
            {isAdmin && authRequests.length > 0 && (
              <button onClick={() => switchTab('profile')} className="relative p-2 rounded-xl bg-rose-500/20 text-rose-300 border border-rose-500/40" title="Заявки в профиле">
                <Bell className="w-4 h-4 animate-bounce" />
                <span className="absolute -top-1 -right-1 w-4 h-4 bg-rose-500 text-white text-[9px] font-bold rounded-full flex items-center justify-center">{authRequests.length}</span>
              </button>
            )}
            <button onClick={handleRefresh} disabled={refreshing} className={`p-2 rounded-xl bg-slate-800/40 border border-slate-700/50 text-slate-300 ${refreshing ? 'animate-spin' : ''}`}>
              <RefreshCw className="w-4 h-4" />
            </button>
            {isAdmin ? (
              <button onClick={handleAdminLogout} className="px-2.5 py-1.5 rounded-xl bg-amber-500/15 text-amber-300 border border-amber-500/30 text-xs font-semibold flex items-center gap-1">
                <Lock className="w-3.5 h-3.5" /> Выйти
              </button>
            ) : !isGuest ? (
              <button onClick={() => { setAdminPasswordInput(''); setShowLoginModal(true); }} className="px-2.5 py-1.5 rounded-xl bg-indigo-600/20 text-indigo-300 border border-indigo-500/40 text-xs font-semibold flex items-center gap-1">
                <KeyRound className="w-3.5 h-3.5" /> Вход
              </button>
            ) : null}
          </div>
        </div>
      </header>

      <main
        onTouchStart={handleTouchStart}
        onTouchEnd={handleTouchEnd}
        className="flex-1 px-4 pt-4 space-y-5 max-w-lg mx-auto w-full overflow-x-hidden"
      >
        <div key={activeTab} className={`space-y-5 ${tabDir === 'right' ? 'animate-slide-right' : 'animate-slide-left'}`}>
          {/* ================= 1. ГЛАВНАЯ ================= */}
          {activeTab === 'home' && (
            <div className="space-y-5 animate-fadeIn">
              <div className="glass-panel rounded-2xl p-4 border border-indigo-500/20">
                <div className="flex items-center justify-between mb-2">
                  <span className="text-xs font-medium text-indigo-300 uppercase tracking-wider flex items-center gap-1.5"><Clock className="w-3.5 h-3.5" /> {currentPairInfo.badge}</span>
                  {currentPair && <span className="text-xs font-bold px-2 py-0.5 rounded-full bg-indigo-500/20 text-indigo-300">{currentPair.time_start} - {currentPair.time_end}</span>}
                </div>

                {currentPair ? (
                  <div>
                    <div className="flex items-center justify-between gap-2 mb-1">
                      <h3 className="text-base font-bold text-white">{currentPair.subject_name}</h3>
                      <div className="flex items-center gap-1 shrink-0">
                        <SubgroupBadge subgroup={currentPair.subgroup} />
                        <LessonTypeBadge type={currentPair.lesson_type} />
                      </div>
                    </div>
                    <p className="text-xs text-slate-400 mb-3">🚪 Ауд. <b>{currentPair.room || '—'}</b> • 📅 {currentPair.date}</p>

                    {canEditAttendance && (
                      <div className="grid grid-cols-4 gap-1.5 mb-3.5">
                        <div className="p-2 rounded-xl bg-emerald-500/10 border border-emerald-500/20 text-center"><span className="text-[10px] text-emerald-400 block">На паре</span><span className="text-sm font-bold text-emerald-300">{currentPairCounters.present}</span></div>
                        <div className="p-2 rounded-xl bg-amber-500/10 border border-amber-500/20 text-center"><span className="text-[10px] text-amber-400 block">Опаздывают</span><span className="text-sm font-bold text-amber-300">{currentPairCounters.late}</span></div>
                        <div className="p-2 rounded-xl bg-rose-500/10 border border-rose-500/20 text-center"><span className="text-[10px] text-rose-400 block">Не придут</span><span className="text-sm font-bold text-rose-300">{currentPairCounters.absent}</span></div>
                        <div className="p-2 rounded-xl bg-slate-800/50 border border-slate-700/40 text-center"><span className="text-[10px] text-slate-400 block">Молчат</span><span className="text-sm font-bold text-slate-300">{currentPairCounters.unknown}</span></div>
                      </div>
                    )}

                    {currentPair.homework_text && (
                      <div className="p-2.5 rounded-xl bg-slate-900/60 border border-slate-800 text-xs text-slate-300 mb-3">
                        <span className="text-amber-400 font-semibold block mb-0.5">📝 Задание:</span>{currentPair.homework_text}
                      </div>
                    )}

                    {!isGuest && (
                      <div className="border-t border-white/5 pt-3">
                        <div className="flex justify-between items-center mb-2">
                          <span className="text-[11px] text-slate-400">Твоя отметка перед парой:</span>
                          {currentPair.my_locked && <span className="text-[10px] text-amber-400 font-bold flex items-center gap-1"><Lock className="w-3 h-3" /> Зафиксировано старостой</span>}
                        </div>
                        <div className="grid grid-cols-4 gap-2">
                          {[
                            { key: 'present', label: 'На паре', icon: CheckCircle2 },
                            { key: 'late', label: 'Опаздываю', icon: Clock },
                            { key: 'absent', label: 'Не приду', icon: XCircle },
                            { key: 'excused', label: 'Уваж.', icon: AlertTriangle }
                          ].map(item => {
                            const Icon = item.icon;
                            const locked = Boolean(currentPair.my_locked);
                            return (
                              <button
                                key={item.key}
                                disabled={locked}
                                onClick={() => handleQuickAttendance(currentPair.id, item.key)}
                                className={`p-2 rounded-xl flex flex-col items-center gap-1 border text-[10px] font-semibold ${
                                  currentPair.my_status === item.key ? ATTENDANCE_CONFIG[item.key].color : 'bg-slate-900/50 border-slate-800 text-slate-400'
                                } ${locked ? 'opacity-60 cursor-not-allowed' : ''}`}
                              >
                                <Icon className="w-4 h-4" />{item.label}
                              </button>
                            );
                          })}
                        </div>
                      </div>
                    )}
                  </div>
                ) : (
                  <div className="text-center py-6 text-slate-400"><BookOpen className="w-8 h-8 mx-auto mb-2 text-slate-600" /><p className="text-sm">Занятий на сегодня нет</p></div>
                )}
              </div>

              <div className="grid grid-cols-2 gap-3">
                <button onClick={() => { switchTab('journal'); if (canEditAttendance) setJournalView('audit'); }} className="glass-panel-interactive rounded-2xl p-3.5 text-left flex items-start gap-3">
                  <div className="p-2.5 rounded-xl bg-indigo-500/20 text-indigo-400 border border-indigo-500/30"><BarChart3 className="w-5 h-5" /></div>
                  <div><h4 className="text-sm font-bold text-white">Аудит и Графики</h4><p className="text-[11px] text-slate-400 mt-0.5">Статистика и рейтинг</p></div>
                </button>
                <button onClick={() => switchTab('schedule')} className="glass-panel-interactive rounded-2xl p-3.5 text-left flex items-start gap-3">
                  <div className="p-2.5 rounded-xl bg-amber-500/20 text-amber-400 border border-amber-500/30"><Calendar className="w-5 h-5" /></div>
                  <div><h4 className="text-sm font-bold text-white">Расписание</h4><p className="text-[11px] text-slate-400 mt-0.5">Пары и ДЗ</p></div>
                </button>
                <button onClick={() => switchTab('knowledge')} className="glass-panel-interactive rounded-2xl p-3.5 text-left flex items-start gap-3">
                  <div className="p-2.5 rounded-xl bg-sky-500/20 text-sky-400 border border-sky-500/30"><FolderGit2 className="w-5 h-5" /></div>
                  <div><h4 className="text-sm font-bold text-white">База знаний</h4><p className="text-[11px] text-slate-400 mt-0.5">Конспекты и файлы</p></div>
                </button>
                {canEditAttendance ? (
                  <button onClick={api.downloadExportExcel} className="glass-panel-interactive rounded-2xl p-3.5 text-left flex items-start gap-3">
                    <div className="p-2.5 rounded-xl bg-emerald-500/20 text-emerald-400 border border-emerald-500/30"><Download className="w-5 h-5" /></div>
                    <div><h4 className="text-sm font-bold text-white">Отчёт .xlsx</h4><p className="text-[11px] text-slate-400 mt-0.5">Выгрузка в Excel</p></div>
                  </button>
                ) : (
                  <button onClick={() => switchTab('profile')} className="glass-panel-interactive rounded-2xl p-3.5 text-left flex items-start gap-3">
                    <div className="p-2.5 rounded-xl bg-emerald-500/20 text-emerald-400 border border-emerald-500/30"><User className="w-5 h-5" /></div>
                    <div><h4 className="text-sm font-bold text-white">Мой профиль</h4><p className="text-[11px] text-slate-400 mt-0.5">Статус и имя</p></div>
                  </button>
                )}
              </div>
            </div>
          )}

          {/* ================= 2. ЖУРНАЛ (И АУДИТ) ================= */}
          {activeTab === 'journal' && (
            canEditAttendance ? (
              <div className="space-y-4 animate-fadeIn">
                <div className={`p-1 rounded-2xl bg-slate-900/80 border border-slate-800 grid ${isAdmin ? 'grid-cols-4' : 'grid-cols-3'}`}>
                  <button onClick={() => setJournalView('table')} className={`py-2 text-[11px] font-bold rounded-xl ${journalView === 'table' ? 'bg-indigo-600 text-white' : 'text-slate-400'}`}>Журнал</button>
                  <button onClick={() => setJournalView('stats')} className={`py-2 text-[11px] font-bold rounded-xl ${journalView === 'stats' ? 'bg-indigo-600 text-white' : 'text-slate-400'}`}>Прогулы</button>
                  <button onClick={() => setJournalView('audit')} className={`py-2 text-[11px] font-bold rounded-xl ${journalView === 'audit' ? 'bg-indigo-600 text-white' : 'text-slate-400'}`}>Аудит 📊</button>
                  {isAdmin && (
                    <button onClick={() => setJournalView('requests')} className={`py-2 text-[11px] font-bold rounded-xl flex items-center justify-center gap-1 ${journalView === 'requests' ? 'bg-indigo-600 text-white' : 'text-slate-400'}`}>
                      Заявки {authRequests.length > 0 && <span className="px-1 bg-rose-500 text-white rounded-full text-[9px]">{authRequests.length}</span>}
                    </button>
                  )}
                </div>

                {journalView === 'table' && (
                  <div className="space-y-4">
                    <div className="flex items-center gap-2 flex-wrap">
                      <input type="date" value={selectedDate} onChange={(e) => setSelectedDate(e.target.value)} className="flex-1 bg-slate-900/90 border border-slate-800 rounded-xl px-3 py-2 text-xs text-white" />
                      <button onClick={() => setSelectedDate(getCrimeaTime().dateStr)} className="px-3 py-2 bg-slate-800 text-slate-300 rounded-xl text-xs font-medium">Сегодня</button>
                      {isAdmin && (
                        <>
                          <button onClick={() => setShowUsernamesModal(true)} className="px-2.5 py-2 bg-slate-800 text-indigo-300 border border-indigo-500/30 rounded-xl text-xs font-bold flex items-center gap-1"><AtSign className="w-3.5 h-3.5" /> ники</button>
                          <button onClick={() => setShowAddStudentModal(true)} className="px-2.5 py-2 bg-indigo-600 text-white rounded-xl text-xs font-bold flex items-center gap-1"><Plus className="w-3.5 h-3.5" /> Студент</button>
                          <button onClick={() => setShowImportModal(true)} className="px-2.5 py-2 bg-emerald-600/20 text-emerald-300 border border-emerald-500/30 rounded-xl text-xs font-bold">Список</button>
                        </>
                      )}
                    </div>

                    {journalData.pairs?.length > 0 ? journalData.pairs.map(pair => (
                      <div key={pair.schedule_id} className="glass-panel rounded-2xl p-4 border border-white/5 space-y-3">
                        <div className="flex items-center justify-between border-b border-white/5 pb-2">
                          <div>
                            <span className="text-[11px] font-bold text-indigo-400">{pair.time_start} - {pair.time_end}</span>
                            <div className="flex items-center gap-1.5 flex-wrap">
                              <h4 className="text-sm font-bold text-white">{pair.subject_name}</h4>
                              <LessonTypeBadge type={pair.lesson_type} />
                              <SubgroupBadge subgroup={pair.subgroup} />
                            </div>
                          </div>
                          <span className="text-xs text-slate-400">Ауд. {pair.room || '—'}</span>
                        </div>

                        <div className="space-y-2">
                          {pair.students.map((st, idx) => (
                            <div key={st.user_id} className="flex items-center justify-between p-2 rounded-xl bg-slate-900/40 border border-slate-800/60 gap-1.5">
                              <div className="flex items-center gap-1.5 min-w-0">
                                <span className="text-[11px] text-slate-500 font-mono w-5">{idx + 1}.</span>
                                <span className={`w-2 h-2 rounded-full shrink-0 ${st.is_active ? 'bg-emerald-400' : 'bg-slate-600'}`} title={st.is_active ? 'Активен' : 'Не зарегистрирован'} />
                                <span className="text-xs font-medium text-slate-200 truncate">{st.full_name}</span>
                                {st.effective_role === 'deputy' && <span className="text-[9px] px-1 py-0.5 rounded bg-indigo-500/20 text-indigo-300">Зам</span>}
                              </div>

                              <div className="flex items-center gap-1 shrink-0">
                                {['present', 'late', 'absent', 'excused'].map(sk => {
                                  const c = ATTENDANCE_CONFIG[sk];
                                  return (
                                    <button key={sk} onClick={() => handleJournalStatusChange(pair.schedule_id, st.user_id, sk)} className={`w-6 h-7 rounded-lg text-[11px] font-bold ${st.status === sk ? c.btnColor : 'bg-slate-800/80 text-slate-400'}`}>
                                      {c.short}
                                    </button>
                                  );
                                })}
                                <button
                                  onClick={() => handleJournalStatusChange(pair.schedule_id, st.user_id, st.status, !st.is_locked)}
                                  title={st.is_locked ? 'Снять замок' : 'Зафиксировать отметку (студент не сможет изменить)'}
                                  className={`p-1.5 rounded-lg border ${st.is_locked ? 'bg-amber-500/20 text-amber-300 border-amber-500/40' : 'bg-slate-800/60 text-slate-500 border-slate-700/40'}`}
                                >
                                  {st.is_locked ? <Lock className="w-3.5 h-3.5" /> : <Unlock className="w-3.5 h-3.5" />}
                                </button>
                                {isAdmin && (
                                  <button onClick={() => { setManagingStudent(st); setEditStudentFio(st.full_name); }} className="p-1 text-slate-400 hover:text-white">
                                    <MoreVertical className="w-4 h-4" />
                                  </button>
                                )}
                              </div>
                            </div>
                          ))}
                        </div>
                      </div>
                    )) : <div className="text-center py-10 text-slate-400 glass-panel rounded-2xl p-6 text-sm">На этот день пар нет</div>}
                  </div>
                )}

                {journalView === 'stats' && (
                  <div className="space-y-4">
                    <div className="glass-panel rounded-2xl p-4 border border-white/5 space-y-3">
                      <div className="flex items-center justify-between">
                        <h3 className="text-sm font-bold text-white">Порог пропусков: {absenceThreshold}</h3>
                        <button onClick={api.downloadExportExcel} className="px-3 py-1.5 rounded-xl bg-emerald-600 text-white text-xs font-bold flex items-center gap-1"><Download className="w-3.5 h-3.5" /> Excel</button>
                      </div>
                      <input type="range" min="1" max="20" value={absenceThreshold} onChange={(e) => { const v = Number(e.target.value); setAbsenceThreshold(v); loadStats(v); }} className="w-full accent-indigo-500" />
                    </div>
                    {statsData.stats?.map((st, idx) => (
                      <div key={st.user_id} className={`glass-panel rounded-2xl p-3.5 border ${st.is_risk ? 'border-rose-500/40' : 'border-white/5'}`}>
                        <div className="flex items-center justify-between mb-2">
                          <span className="text-xs font-bold text-white">{idx + 1}. {st.full_name} {st.is_risk && <span className="ml-1 px-1.5 py-0.5 rounded bg-rose-500/20 text-rose-400 text-[10px]">На грани</span>}</span>
                          <span className="text-xs font-bold text-emerald-400">{st.attendance_percent}%</span>
                        </div>
                        <div className="w-full h-1.5 bg-slate-800 rounded-full overflow-hidden mb-2"><div className="h-full bg-indigo-500 rounded-full" style={{ width: `${st.attendance_percent}%` }} /></div>
                        <div className="flex justify-between text-[11px] text-slate-400">
                          <span>П: <b className="text-emerald-400">{st.present_count}</b></span><span>О: <b className="text-amber-400">{st.late_count}</b></span>
                          <span>Н: <b className="text-rose-400">{st.absent_count}</b></span><span>У: <b className="text-sky-400">{st.excused_count}</b></span>
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                {journalView === 'audit' && renderAuditSection()}

                {journalView === 'requests' && isAdmin && renderAdminRequestsAndGuests()}
              </div>
            ) : (
              <div className="animate-fadeIn">{renderAuditSection()}</div>
            )
          )}

          {/* ================= 3. РАСПИСАНИЕ ================= */}
          {activeTab === 'schedule' && (
            <div className="space-y-4 animate-fadeIn">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-1.5 flex-1">
                  <input type="date" value={selectedDate} onChange={(e) => setSelectedDate(e.target.value)} className="bg-slate-900/90 border border-slate-800 rounded-xl px-3 py-2 text-xs text-white flex-1" />
                  <button onClick={() => setSelectedDate(getCrimeaTime().dateStr)} className="px-2.5 py-2 bg-slate-800 text-slate-300 rounded-xl text-xs font-medium">Сегодня</button>
                </div>
                {isAdmin && (
                  <div className="flex items-center gap-1.5">
                    <button onClick={handleKfuSync} disabled={kfuSyncing} className="px-2.5 py-2 rounded-xl bg-slate-800 text-indigo-300 border border-indigo-500/30 text-xs font-bold flex items-center gap-1">
                      <RefreshCw className={`w-3.5 h-3.5 ${kfuSyncing ? 'animate-spin' : ''}`} /> КФУ
                    </button>
                    <button onClick={() => { setEditingSchedule(null); setScheduleForm({ subject_id: subjects[0]?.id || '', date: selectedDate, time_start: '08:30', time_end: '10:00', room: '', lesson_type: 'ПЗ', subgroup: 0, homework_text: '', notify: true }); setShowScheduleModal(true); }} className="px-3 py-2 rounded-xl bg-indigo-600 text-white text-xs font-bold flex items-center gap-1"><Plus className="w-4 h-4" /> Пара</button>
                  </div>
                )}
              </div>

              <div className="space-y-3">
                {scheduleItems?.length > 0 ? (() => {
                  const { dateStr: todayLocal, nowMin } = getCrimeaTime();
                  const isToday = selectedDate === todayLocal;
                  const hasLive = isToday && scheduleItems.some(p => nowMin >= toMinutes(p.time_start) && nowMin <= toMinutes(p.time_end));
                  const nextItem = isToday ? scheduleItems.find(p => toMinutes(p.time_start) > nowMin) : null;

                  return scheduleItems.map((item, idx) => {
                    const sMin = toMinutes(item.time_start);
                    const eMin = toMinutes(item.time_end);
                    const isLive = isToday && nowMin >= sMin && nowMin <= eMin;
                    const isDone = isToday && nowMin > eMin;
                    const isNext = isToday && nextItem?.id === item.id;
                    const prevDone = idx > 0 && isToday && nowMin > toMinutes(scheduleItems[idx - 1].time_end);
                    const showBreak = isNext && !hasLive && prevDone;

                    const cardStyle = isLive
                      ? 'border-emerald-500/60 bg-emerald-950/20 shadow-lg shadow-emerald-950/40'
                      : isNext
                      ? 'border-amber-500/60 bg-amber-950/15 shadow-lg shadow-amber-950/30'
                      : isDone
                      ? 'border-white/5 opacity-60'
                      : 'border-white/5';

                    return (
                      <React.Fragment key={item.id}>
                        {showBreak && (
                          <div className="rounded-xl px-4 py-2.5 bg-amber-500/10 border border-amber-500/30 flex items-center justify-between text-xs text-amber-200 font-semibold">
                            <span>☕ Сейчас перемена</span>
                            <span>До пары: {formatCountdown(sMin - nowMin)}</span>
                          </div>
                        )}

                        <div className={`glass-panel rounded-2xl p-4 border space-y-3 transition-all ${cardStyle}`}>
                          {isToday && (isLive || isNext || isDone) && (
                            <div className="flex items-center justify-between text-[11px] font-bold">
                              {isLive && <span className="text-emerald-400">🟢 Текущая пара • осталось {formatCountdown(eMin - nowMin)}</span>}
                              {isNext && <span className="text-amber-400">🟠 Следующая пара • через {formatCountdown(sMin - nowMin)}</span>}
                              {isDone && <span className="text-slate-400">✅ Пара прошла</span>}
                            </div>
                          )}

                          <div className="flex items-start justify-between gap-2">
                            <div className="flex-1 min-w-0">
                              <div className="flex items-center gap-2 mb-1">
                                <span className={`text-xs font-bold px-2 py-0.5 rounded-lg border ${
                                  isLive ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40'
                                  : isNext ? 'bg-amber-500/20 text-amber-300 border-amber-500/40'
                                  : 'bg-indigo-500/20 text-indigo-300 border-indigo-500/30'
                                }`}>{item.time_start} - {item.time_end}</span>
                                <span className="text-xs text-slate-400 truncate">Ауд. <b>{item.room || '—'}</b></span>
                              </div>
                              <div className="flex items-center gap-1.5 flex-wrap">
                                <h3 className="text-base font-bold text-white">{item.subject_name}</h3>
                                <LessonTypeBadge type={item.lesson_type} />
                                <SubgroupBadge subgroup={item.subgroup} />
                              </div>
                            </div>
                            {isAdmin && (
                              <div className="flex items-center gap-1 shrink-0">
                                <button onClick={() => { setEditingSchedule(item); setScheduleForm({ subject_id: item.subject_id, date: item.date, time_start: item.time_start, time_end: item.time_end, room: item.room, lesson_type: item.lesson_type || '', subgroup: item.subgroup || 0, homework_text: item.homework_text || '', notify: false }); setShowScheduleModal(true); }} className="p-1.5 text-slate-400 hover:text-indigo-400"><Edit2 className="w-3.5 h-3.5" /></button>
                                <button onClick={async () => { if (window.confirm('Удалить пару?')) { await api.deleteSchedule(item.id); loadSchedule(selectedDate); } }} className="p-1.5 text-slate-400 hover:text-rose-400"><Trash2 className="w-3.5 h-3.5" /></button>
                              </div>
                            )}
                          </div>

                          <div className="p-3 rounded-xl bg-slate-900/60 border border-slate-800/80 text-xs">
                            <span className="font-semibold text-amber-400 block mb-1">📝 Домашнее задание:</span>
                            <p className="text-slate-300">{item.homework_text || 'Задание не назначено'}</p>
                          </div>

                          {!isGuest && (
                            <div className="flex items-center justify-between pt-2 border-t border-white/5">
                              <span className="text-[11px] text-slate-400 flex items-center gap-1">
                                Мой статус: {item.my_locked && <Lock className="w-3 h-3 text-amber-400" />}
                              </span>
                              <div className="flex items-center gap-1.5">
                                {['present', 'late', 'absent'].map(sk => {
                                  const c = ATTENDANCE_CONFIG[sk];
                                  return (
                                    <button key={sk} disabled={Boolean(item.my_locked)} onClick={() => handleQuickAttendance(item.id, sk)} className={`px-2 py-1 rounded-lg text-[10px] font-semibold border ${item.my_status === sk ? c.color : 'bg-slate-900/60 border-slate-800 text-slate-400'} ${item.my_locked ? 'opacity-60 cursor-not-allowed' : ''}`}>
                                      {c.label}
                                    </button>
                                  );
                                })}
                              </div>
                            </div>
                          )}
                        </div>
                      </React.Fragment>
                    );
                  });
                })() : <div className="text-center py-12 text-slate-400 glass-panel rounded-2xl p-6 text-sm">На {selectedDate} пар не запланировано</div>}
              </div>
            </div>
          )}

          {/* ================= 4. БАЗА ЗНАНИЙ ================= */}
          {activeTab === 'knowledge' && (
            <div className="space-y-4 animate-fadeIn">
              <div className="flex items-center gap-2">
                <div className="relative flex-1">
                  <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
                  <input type="text" placeholder="Поиск файлов..." value={searchQuery} onChange={(e) => setSearchQuery(e.target.value)} className="w-full bg-slate-900/90 border border-slate-800 rounded-xl pl-9 pr-3 py-2 text-xs text-white" />
                </div>
                {isAdmin && (
                  <button onClick={() => { setMaterialForm({ title_prefix: '', category: 'Конспект', subject_id: subjects[0]?.id || '', schedule_id: '', notify: true, files: [] }); setShowMaterialModal(true); }} className="px-3 py-2 rounded-xl bg-indigo-600 text-white text-xs font-bold flex items-center gap-1">
                    <Upload className="w-4 h-4" /> Загрузить
                  </button>
                )}
              </div>

              <div className="flex items-center gap-1.5 overflow-x-auto pb-1">
                {CATEGORIES.map(cat => (
                  <button key={cat} onClick={() => setSelectedCategory(cat)} className={`px-3 py-1.5 rounded-xl text-xs font-semibold whitespace-nowrap border ${selectedCategory === cat ? 'bg-indigo-600 text-white border-indigo-500' : 'bg-slate-900/80 text-slate-400 border-slate-800'}`}>{cat}</button>
                ))}
              </div>

              <select value={selectedSubjectFilter} onChange={(e) => setSelectedSubjectFilter(e.target.value)} className="w-full bg-slate-900/90 border border-slate-800 rounded-xl px-3 py-2 text-xs text-slate-300">
                <option value="all">Все дисциплины</option>
                {subjects.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}
              </select>

              <div className="space-y-2.5">
                {filteredMaterials.length > 0 ? filteredMaterials.map(mat => (
                  <div key={mat.id} className="glass-panel rounded-2xl p-3.5 border border-white/5 space-y-2">
                    <div className="flex items-start justify-between">
                      <div>
                        <div className="flex items-center gap-2 mb-1"><span className="px-2 py-0.5 rounded-md text-[10px] font-bold bg-indigo-500/20 text-indigo-300">{mat.category}</span><span className="text-[11px] text-slate-400">{mat.subject_name}</span></div>
                        <h4 className="text-sm font-bold text-white">{mat.title}</h4>
                      </div>
                      {isAdmin && <button onClick={async () => { if (window.confirm('Удалить?')) { await api.deleteMaterial(mat.id); loadMaterials(); } }} className="p-1.5 text-slate-400 hover:text-rose-400"><Trash2 className="w-3.5 h-3.5" /></button>}
                    </div>
                    <div className="flex items-center justify-between pt-2 border-t border-white/5 text-[11px] text-slate-400">
                      <span>Загрузил: {mat.uploaded_by}</span>
                      <div className="flex items-center gap-1.5">
                        <button
                          onClick={async () => {
                            try {
                              const res = await api.sendMaterialToTg(mat.id);
                              showToast(res?.message ? `📩 ${res.message}` : '📩 Файл отправлен вам в Telegram!', 'success');
                            } catch (err) {
                              showToast(err.message || 'Ошибка отправки', 'error');
                            }
                          }}
                          className="px-2.5 py-1 rounded-xl bg-emerald-600/25 text-emerald-300 border border-emerald-500/40 font-bold flex items-center gap-1"
                        >
                          📩 В ТГ
                        </button>
                        <button
                          onClick={async () => {
                            try {
                              await api.openMaterial(mat);
                            } catch (err) {
                              showToast(err.message || 'Ошибка открытия файла', 'error');
                            }
                          }}
                          className="px-3 py-1 rounded-xl bg-indigo-600/30 text-indigo-300 border border-indigo-500/40 font-bold flex items-center gap-1"
                        >
                          <Download className="w-3.5 h-3.5" /> Открыть
                        </button>
                      </div>
                    </div>
                  </div>
                )) : <div className="text-center py-10 text-slate-400 glass-panel rounded-2xl p-6 text-sm">Материалы не найдены</div>}
              </div>
            </div>
          )}

          {/* ================= 5. ПРОФИЛЬ ================= */}
          {activeTab === 'profile' && (
            <div className="space-y-4 animate-fadeIn">
              <div className="glass-panel rounded-2xl p-5 border border-indigo-500/25 space-y-4">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-3">
                    <div className="w-12 h-12 rounded-2xl bg-indigo-600/30 border border-indigo-500/40 flex items-center justify-center text-indigo-200 font-extrabold text-base">261</div>
                    <div>
                      <h3 className="text-base font-bold text-white">{user?.full_name}</h3>
                      <div className="flex items-center gap-2 mt-1">
                        <span className="text-xs font-semibold text-amber-300">{roleLabel}</span>
                        {user?.username && <span className="text-xs text-slate-400">@{user.username}</span>}
                      </div>
                    </div>
                  </div>
                  {!isGuest && (
                    <button onClick={() => { setMyNewName(user?.full_name || ''); setShowEditMyNameModal(true); }} className="p-2 rounded-xl bg-slate-800 text-indigo-300 border border-slate-700" title="Изменить ФИО">
                      <Edit2 className="w-4 h-4" />
                    </button>
                  )}
                </div>

                <div className="grid grid-cols-2 gap-2 pt-3 border-t border-white/5 text-xs">
                  <div className="p-3 rounded-xl bg-slate-900/60">
                    <span className="text-[10px] text-slate-400 block">Статус аккаунта</span>
                    <b className="text-emerald-300">{isGuest ? '👁 Гостевой' : user?.is_active ? '🟢 Активен' : '⚪ Не зарегистрирован'}</b>
                  </div>
                  <div className="p-3 rounded-xl bg-slate-900/60">
                    <span className="text-[10px] text-slate-400 block">Группа и подгруппа</span>
                    <b className="text-white">С(ПГС)-б-о 261{user?.subgroup ? ` • ${user.subgroup} ПГ` : ''}</b>
                  </div>
                </div>

                {!isGuest && (
                  <div className="flex items-center justify-between p-3 rounded-xl bg-slate-900/60 border border-slate-800 text-xs">
                    <span className="font-semibold text-slate-200">Уведомления и авторасписание (20:00)</span>
                    <button
                      onClick={async () => { const r = await api.toggleNotify(); setUser(p => ({ ...p, notify_enabled: r.notify_enabled })); showToast(r.notify_enabled ? '🔔 Включены' : '🔕 Выключены'); }}
                      className={`px-3 py-1.5 rounded-lg font-bold ${user?.notify_enabled ? 'bg-indigo-600 text-white' : 'bg-slate-700 text-slate-300'}`}
                    >
                      {user?.notify_enabled ? 'Вкл 🔔' : 'Выкл 🔕'}
                    </button>
                  </div>
                )}

                <div className="flex items-center justify-between p-3 rounded-xl bg-slate-900/60 border border-slate-800 text-xs">
                  <div>
                    <span className="font-semibold text-slate-200 block">Эффект «Жидкое стекло»</span>
                    <span className="text-[10px] text-slate-400">Как в iOS • плавные анимации всегда вкл</span>
                  </div>
                  <button
                    onClick={() => setLiquidGlass(v => !v)}
                    className={`px-3 py-1.5 rounded-lg font-bold ${liquidGlass ? 'bg-indigo-600 text-white shadow-md shadow-indigo-500/30' : 'bg-slate-700 text-slate-300'}`}
                  >
                    {liquidGlass ? 'Стекло 🫧' : 'Обычный 🌑'}
                  </button>
                </div>

                {isAdmin ? (
                  <button onClick={handleAdminLogout} className="w-full py-2.5 rounded-xl bg-rose-600/20 text-rose-300 border border-rose-500/30 font-bold text-xs flex items-center justify-center gap-2">
                    <Lock className="w-4 h-4" /> Выйти из режима старосты
                  </button>
                ) : isGuest ? (
                  <button onClick={() => { setFioInput(''); setShowGuestFioModal(true); }} className="w-full py-2.5 rounded-xl bg-indigo-600 text-white font-bold text-xs flex items-center justify-center gap-2">
                    <UserCheck className="w-4 h-4" /> Я из группы — ввести ФИО
                  </button>
                ) : (
                  <button onClick={() => { setAdminPasswordInput(''); setShowLoginModal(true); }} className="w-full py-2.5 rounded-xl bg-indigo-600 text-white font-bold text-xs flex items-center justify-center gap-2">
                    <KeyRound className="w-4 h-4" /> Войти как староста
                  </button>
                )}
              </div>

              {isAdmin && renderAdminRequestsAndGuests()}

              {renderAuditSection()}
            </div>
          )}
        </div>
      </main>

      <nav className="liquid-nav fixed bottom-0 left-0 right-0 z-40 bg-slate-950/90 backdrop-blur-xl border-t border-white/10 px-2 py-2 transition-all duration-300">
        <div className="max-w-lg mx-auto grid grid-cols-5 liquid-droplet-track">
          <div
            className="liquid-droplet"
            style={{ transform: `translateX(${Math.max(0, TAB_ORDER.indexOf(activeTab)) * 100}%)` }}
          />
          {[
            { id: 'home', label: 'Главная', icon: LayoutDashboard },
            { id: 'journal', label: canEditAttendance ? 'Журнал' : 'Аудит', icon: canEditAttendance ? ClipboardList : BarChart3 },
            { id: 'schedule', label: 'Пары', icon: Calendar },
            { id: 'knowledge', label: 'Файлы', icon: FolderGit2 },
            { id: 'profile', label: 'Профиль', icon: User }
          ].map(tab => {
            const Icon = tab.icon;
            const isAct = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                onClick={() => switchTab(tab.id)}
                className={`relative z-10 flex flex-col items-center py-1.5 rounded-xl transition-colors duration-200 ${isAct ? 'text-white font-bold' : 'text-slate-400'}`}
              >
                <Icon className={`w-5 h-5 mb-0.5 transition-transform duration-300 ${isAct ? 'scale-110 text-indigo-300' : ''}`} />
                <span className="text-[10px]">{tab.label}</span>
              </button>
            );
          })}
        </div>
      </nav>

      {/* Модалки */}
      {showLoginModal && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-md flex items-center justify-center p-4">
          <div className="glass-dropdown w-full max-w-sm rounded-2xl p-5 border border-indigo-500/30 space-y-4">
            <div className="flex justify-between items-center border-b border-white/10 pb-3">
              <h3 className="text-base font-bold text-white flex items-center gap-2"><ShieldCheck className="w-5 h-5 text-indigo-400" /> Вход для старосты</h3>
              <button onClick={() => setShowLoginModal(false)}><X className="w-5 h-5 text-slate-400" /></button>
            </div>
            <form onSubmit={handleAdminLogin} className="space-y-3 text-xs">
              <input type="password" placeholder="Пароль..." value={adminPasswordInput} onChange={(e) => setAdminPasswordInput(e.target.value)} required autoFocus className="w-full bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-white" />
              <div className="flex justify-end gap-2">
                <button type="button" onClick={() => setShowLoginModal(false)} className="px-4 py-2 rounded-xl bg-slate-800 text-slate-300">Отмена</button>
                <button type="submit" disabled={loginLoading} className="px-4 py-2 rounded-xl bg-indigo-600 text-white font-bold flex items-center gap-1"><Unlock className="w-3.5 h-3.5" /> Войти</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {showGuestFioModal && isGuest && (
        <div className="fixed inset-0 z-50 bg-black/85 backdrop-blur-md flex items-center justify-center p-4">
          <div className="glass-dropdown w-full max-w-sm rounded-2xl p-5 border border-indigo-500/40 space-y-4">
            <div className="flex justify-between items-center border-b border-white/10 pb-3">
              <div className="flex items-center gap-2"><UserCheck className="w-5 h-5 text-indigo-400" /><h3 className="text-base font-bold text-white">Авторизация в группе</h3></div>
              <button onClick={() => setShowGuestFioModal(false)}><X className="w-5 h-5 text-slate-400" /></button>
            </div>
            <p className="text-xs text-slate-300">Введите ваши <b>Фамилию, Имя и Отчество</b> для проверки по списку группы <b>{groupName}</b>.</p>
            <form onSubmit={handleSaveProfile} className="space-y-3 text-xs">
              <input type="text" placeholder="Например: Иванов Иван Иванович" value={fioInput} onChange={(e) => setFioInput(e.target.value)} required autoFocus className="w-full bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-white" />
              <button type="submit" disabled={fioSaving} className="w-full py-2.5 rounded-xl bg-indigo-600 text-white font-bold">{fioSaving ? 'Проверка...' : 'Проверить ФИО'}</button>
            </form>
          </div>
        </div>
      )}

      {showEditMyNameModal && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-md flex items-center justify-center p-4">
          <div className="glass-dropdown w-full max-w-sm rounded-2xl p-5 border border-indigo-500/30 space-y-4">
            <div className="flex justify-between items-center border-b border-white/10 pb-3"><h3 className="text-base font-bold text-white">Изменить ФИО</h3><button onClick={() => setShowEditMyNameModal(false)}><X className="w-5 h-5 text-slate-400" /></button></div>
            <form onSubmit={handleUpdateMyName} className="space-y-3 text-xs">
              <input type="text" value={myNewName} onChange={(e) => setMyNewName(e.target.value)} required className="w-full bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-white" />
              <button type="submit" className="w-full py-2.5 rounded-xl bg-indigo-600 text-white font-bold">Сохранить</button>
            </form>
          </div>
        </div>
      )}

      {showUsernamesModal && isAdmin && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-md flex items-center justify-center p-4">
          <div className="glass-dropdown w-full max-w-md rounded-2xl p-5 border border-white/15 space-y-3 max-h-[85vh] flex flex-col">
            <div className="flex justify-between items-center border-b border-white/10 pb-2">
              <h3 className="text-sm font-bold text-white flex items-center gap-2"><Users className="w-4 h-4 text-indigo-400" /> Группа и @usernames ({activeRoster.length})</h3>
              <button onClick={() => setShowUsernamesModal(false)}><X className="w-5 h-5 text-slate-400" /></button>
            </div>
            <div className="overflow-y-auto space-y-2 text-xs">
              {activeRoster.map((u, idx) => (
                <div key={u.id} className="flex items-center justify-between p-2.5 rounded-xl bg-slate-900/70 border border-slate-800">
                  <div>
                    <p className="font-bold text-white">{idx + 1}. {u.full_name} <span className="text-[10px] text-sky-400 font-semibold">({u.subgroup || (idx < 14 ? 1 : 2)} ПГ)</span></p>
                    <span className="text-indigo-400">{u.username ? `@${u.username}` : 'Не привязан к ТГ'}</span>
                  </div>
                  <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${u.is_active ? 'bg-emerald-500/20 text-emerald-300' : 'bg-slate-800 text-slate-400'}`}>{u.is_active ? 'Активен' : 'Не зарегистрирован'}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {managingStudent && isAdmin && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-md flex items-center justify-center p-4">
          <div className="glass-dropdown w-full max-w-sm rounded-2xl p-5 border border-indigo-500/30 space-y-4 text-xs">
            <div className="flex justify-between items-center border-b border-white/10 pb-2"><h3 className="text-sm font-bold text-white">{managingStudent.full_name}</h3><button onClick={() => setManagingStudent(null)}><X className="w-5 h-5 text-slate-400" /></button></div>
            <div className="space-y-2">
              <label className="text-slate-300 font-semibold block">Редактировать ФИО</label>
              <div className="flex gap-2">
                <input type="text" value={editStudentFio} onChange={(e) => setEditStudentFio(e.target.value)} className="flex-1 bg-slate-900 border border-slate-700 rounded-xl p-2 text-white" />
                <button onClick={() => handleUpdateManagedStudent({ full_name: editStudentFio })} className="px-3 py-2 rounded-xl bg-indigo-600 text-white font-bold">ОК</button>
              </div>
            </div>
            <div className="space-y-2 pt-2 border-t border-white/10">
              <label className="text-slate-300 font-semibold block">Назначить замом старосты</label>
              <div className="flex gap-2">
                <select value={deputyHours} onChange={(e) => setDeputyHours(Number(e.target.value))} className="flex-1 bg-slate-900 border border-slate-700 rounded-xl p-2 text-white">
                  <option value={24}>24 часа (1 день)</option><option value={72}>3 дня</option><option value={168}>7 дней</option><option value={720}>30 дней</option>
                </select>
                <button onClick={() => handleUpdateManagedStudent({ deputy_hours: deputyHours })} className="px-3 py-2 rounded-xl bg-amber-600 text-white font-bold">Выдать</button>
              </div>
              {managingStudent.effective_role === 'deputy' && <button onClick={() => handleUpdateManagedStudent({ deputy_hours: 0 })} className="w-full py-1.5 rounded-lg bg-slate-800 text-amber-300">Снять зама</button>}
            </div>
            <div className="grid grid-cols-2 gap-2 pt-2 border-t border-white/10">
              <button onClick={() => handleUpdateManagedStudent({ is_blocked: true })} className="py-2 rounded-xl bg-rose-600/20 text-rose-300 border border-rose-500/30 font-bold">В ЧС</button>
              <button onClick={handleDeleteManagedStudent} className="py-2 rounded-xl bg-rose-600 text-white font-bold">Удалить</button>
            </div>
          </div>
        </div>
      )}

      {showAddStudentModal && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-md flex items-center justify-center p-4">
          <div className="glass-dropdown w-full max-w-sm rounded-2xl p-5 border border-indigo-500/30 space-y-3 text-xs">
            <div className="flex justify-between items-center border-b border-white/10 pb-2"><h3 className="text-sm font-bold text-white">Добавить студента</h3><button onClick={() => setShowAddStudentModal(false)}><X className="w-5 h-5 text-slate-400" /></button></div>
            <form onSubmit={handleAddManualStudent} className="space-y-3">
              <input type="text" placeholder="Иванов Иван Иванович" value={newStudentFio} onChange={(e) => setNewStudentFio(e.target.value)} required autoFocus className="w-full bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-white" />
              <button type="submit" className="w-full py-2.5 rounded-xl bg-indigo-600 text-white font-bold">Добавить</button>
            </form>
          </div>
        </div>
      )}

      {showImportModal && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-md flex items-center justify-center p-4">
          <div className="glass-dropdown w-full max-w-md rounded-2xl p-5 border border-indigo-500/30 space-y-3 text-xs">
            <div className="flex justify-between items-center border-b border-white/10 pb-2"><h3 className="text-sm font-bold text-white">Импорт списка группы</h3><button onClick={() => setShowImportModal(false)}><X className="w-5 h-5 text-slate-400" /></button></div>
            <form onSubmit={handleBulkImport} className="space-y-3">
              <textarea rows={8} placeholder={"Иванов Иван Иванович\nПетрова Анна Сергеевна"} value={importLines} onChange={(e) => setImportLines(e.target.value)} required className="w-full bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-white" />
              <button type="submit" className="w-full py-2.5 rounded-xl bg-emerald-600 text-white font-bold">Загрузить список</button>
            </form>
          </div>
        </div>
      )}

      {showScheduleModal && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="glass-dropdown w-full max-w-md rounded-2xl p-5 border border-white/15 space-y-3 text-xs">
            <div className="flex justify-between items-center border-b border-white/10 pb-2"><h3 className="text-sm font-bold text-white">{editingSchedule ? 'Редактировать' : 'Новая пара'}</h3><button onClick={() => setShowScheduleModal(false)}><X className="w-5 h-5 text-slate-400" /></button></div>
            <form onSubmit={handleSaveSchedule} className="space-y-3">
              <select value={scheduleForm.subject_id} onChange={(e) => setScheduleForm({ ...scheduleForm, subject_id: Number(e.target.value) })} required className="w-full bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-white">
                <option value="">Выберите предмет</option>{subjects.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}
              </select>
              <div className="grid grid-cols-2 gap-2">
                <input type="date" value={scheduleForm.date} onChange={(e) => setScheduleForm({ ...scheduleForm, date: e.target.value })} required className="bg-slate-900 border border-slate-700 rounded-xl p-2 text-white" />
                <input type="text" placeholder="Ауд." value={scheduleForm.room} onChange={(e) => setScheduleForm({ ...scheduleForm, room: e.target.value })} required className="bg-slate-900 border border-slate-700 rounded-xl p-2 text-white" />
              </div>
              <div className="grid grid-cols-2 gap-2">
                <select value={scheduleForm.lesson_type} onChange={(e) => setScheduleForm({ ...scheduleForm, lesson_type: e.target.value })} className="bg-slate-900 border border-slate-700 rounded-xl p-2 text-white">
                  <option value="ПЗ">ПЗ (зелёный)</option><option value="ЛК">ЛК (жёлтый)</option><option value="ЛР">ЛР (синий)</option>
                </select>
                <select value={scheduleForm.subgroup} onChange={(e) => setScheduleForm({ ...scheduleForm, subgroup: Number(e.target.value) })} className="bg-slate-900 border border-slate-700 rounded-xl p-2 text-white">
                  <option value={0}>Вся группа</option><option value={1}>1 подгруппа</option><option value={2}>2 подгруппа</option>
                </select>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <input type="time" value={scheduleForm.time_start} onChange={(e) => setScheduleForm({ ...scheduleForm, time_start: e.target.value })} required className="bg-slate-900 border border-slate-700 rounded-xl p-2 text-white" />
                <input type="time" value={scheduleForm.time_end} onChange={(e) => setScheduleForm({ ...scheduleForm, time_end: e.target.value })} required className="bg-slate-900 border border-slate-700 rounded-xl p-2 text-white" />
              </div>
              <textarea rows={3} placeholder="Домашнее задание..." value={scheduleForm.homework_text} onChange={(e) => setScheduleForm({ ...scheduleForm, homework_text: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-white" />
              <label className="flex items-center gap-2"><input type="checkbox" checked={scheduleForm.notify} onChange={(e) => setScheduleForm({ ...scheduleForm, notify: e.target.checked })} /> Уведомить группу</label>
              <button type="submit" className="w-full py-2.5 rounded-xl bg-indigo-600 text-white font-bold">Сохранить</button>
            </form>
          </div>
        </div>
      )}

      {showMaterialModal && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="glass-dropdown w-full max-w-md rounded-2xl p-5 border border-white/15 space-y-3 text-xs">
            <div className="flex justify-between items-center border-b border-white/10 pb-2"><h3 className="text-sm font-bold text-white flex items-center gap-2"><FilePlus2 className="w-4 h-4 text-indigo-400" /> Загрузить файлы</h3><button onClick={() => setShowMaterialModal(false)}><X className="w-5 h-5 text-slate-400" /></button></div>
            <form onSubmit={handleUploadMaterialsBatch} className="space-y-3">
              <input type="file" multiple required onChange={(e) => setMaterialForm({ ...materialForm, files: e.target.files })} className="w-full text-slate-300 file:mr-3 file:py-2 file:px-3 file:rounded-xl file:border-0 file:bg-indigo-600 file:text-white" />
              {materialForm.files?.length > 0 && <div className="p-2 rounded-xl bg-slate-900/70 border border-slate-800 max-h-24 overflow-y-auto space-y-1"><span className="text-indigo-400 font-bold block">Выбрано: {materialForm.files.length}</span>{Array.from(materialForm.files).map((f, i) => <div key={i} className="truncate text-slate-300">• {f.name}</div>)}</div>}
              <input type="text" placeholder="Общий заголовок (необязательно)" value={materialForm.title_prefix} onChange={(e) => setMaterialForm({ ...materialForm, title_prefix: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-white" />
              <div className="grid grid-cols-2 gap-2">
                <select value={materialForm.category} onChange={(e) => setMaterialForm({ ...materialForm, category: e.target.value })} className="bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-white">{CATEGORIES.filter(c => c !== 'Все').map(cat => <option key={cat} value={cat}>{cat}</option>)}</select>
                <select value={materialForm.subject_id} onChange={(e) => setMaterialForm({ ...materialForm, subject_id: e.target.value })} required className="bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-white"><option value="">Предмет</option>{subjects.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
              </div>
              <label className="flex items-center gap-2"><input type="checkbox" checked={materialForm.notify} onChange={(e) => setMaterialForm({ ...materialForm, notify: e.target.checked })} /> Уведомить группу</label>
              <button type="submit" disabled={uploading} className="w-full py-2.5 rounded-xl bg-indigo-600 text-white font-bold">{uploading ? 'Загрузка...' : 'Загрузить все'}</button>
            </form>
          </div>
        </div>
      )}

      {showToolsModal && (
        <div className="fixed inset-0 z-50 bg-black/85 backdrop-blur-md flex items-center justify-center p-4">
          <div className="glass-dropdown w-full max-w-md rounded-2xl p-5 border border-indigo-500/30 space-y-4 max-h-[85vh] flex flex-col">
            <div className="flex justify-between items-center border-b border-white/10 pb-3">
              <div>
                <h3 className="text-base font-bold text-white">🏗️ Путь строителя ПГС</h3>
                <p className="text-[11px] text-slate-400">Инструмент обновляется каждые 2 недели без прогулов</p>
              </div>
              <button onClick={() => setShowToolsModal(false)}><X className="w-5 h-5 text-slate-400" /></button>
            </div>

            <div className="overflow-y-auto space-y-2.5 text-xs pr-1">
              {CONSTRUCTION_TOOLS.map((t, idx) => {
                const days = myAudit?.summary?.streak_days || 0;
                const unlocked = days >= t.minDays;
                const isCurrent = getToolInfo(days).level === idx + 1;
                return (
                  <div key={t.name} className={`p-3 rounded-2xl border flex items-center gap-3 ${isCurrent ? `bg-gradient-to-r ${t.glow}` : unlocked ? 'bg-slate-900/70 border-emerald-500/30' : 'bg-slate-950/60 border-slate-800/70 opacity-60'}`}>
                    <div className="w-11 h-11 rounded-xl bg-slate-950/70 border border-white/10 flex items-center justify-center text-2xl shrink-0">
                      {unlocked ? t.icon : '🔒'}
                    </div>
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center justify-between gap-2">
                        <h4 className="font-bold text-white truncate">{t.name}</h4>
                        <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold border shrink-0 ${unlocked ? t.badge : 'text-slate-400 bg-slate-800 border-slate-700'}`}>
                          {t.minDays === 0 ? 'Старт' : `${t.minDays} дн. (${t.minDays / 7} нед.)`}
                        </span>
                      </div>
                      <p className="text-[11px] text-slate-300 mt-0.5">{t.desc}</p>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      )}

      {toast && (
        <div className="fixed top-16 left-1/2 -translate-x-1/2 z-50 px-4 py-2.5 rounded-2xl glass-dropdown shadow-2xl border border-white/20 text-xs font-semibold text-white flex items-center gap-2">
          <Sparkles className="w-4 h-4 text-indigo-400" /><span>{toast.message}</span>
        </div>
      )}
    </div>
  );
}