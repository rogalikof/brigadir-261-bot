import React, { useState, useEffect, useMemo } from 'react';
import {
  LayoutDashboard, Calendar, ClipboardList, FolderGit2, Bell, BellOff,
  Plus, Edit2, Trash2, Download, Upload, CheckCircle2, Clock, XCircle,
  AlertTriangle, BookOpen, UserCheck, Building, GraduationCap, Sparkles,
  Search, RefreshCw, X, Lock, Unlock, KeyRound, ShieldCheck, MoreVertical,
  Users, Ban, Award, Flame, BarChart3, Eye, AtSign, FilePlus2
} from 'lucide-react';
import { api, initTelegram, getTelegramWebApp } from './api';

const ATTENDANCE_CONFIG = {
  present: { label: 'На паре', short: 'П', color: 'text-emerald-400 bg-emerald-500/15 border-emerald-500/30', btnColor: 'bg-emerald-600 hover:bg-emerald-500 text-white' },
  late: { label: 'Опоздание', short: 'О', color: 'text-amber-400 bg-amber-500/15 border-amber-500/30', btnColor: 'bg-amber-600 hover:bg-amber-500 text-white' },
  absent: { label: 'Не пришёл', short: 'Н', color: 'text-rose-400 bg-rose-500/15 border-rose-500/30', btnColor: 'bg-rose-600 hover:bg-rose-500 text-white' },
  excused: { label: 'Уважительная', short: 'У', color: 'text-sky-400 bg-sky-500/15 border-sky-500/30', btnColor: 'bg-sky-600 hover:bg-sky-500 text-white' },
  unknown: { label: 'Не отмечен', short: '—', color: 'text-slate-400 bg-slate-800/60 border-slate-700/50', btnColor: 'bg-slate-700 hover:bg-slate-600 text-slate-200' }
};

const CATEGORIES = ["Все", "Конспект", "Методичка", "ДЗ", "Шпаргалка", "Другое"];

function LessonTypeBadge({ type }) {
  if (!type) return null;
  const upper = type.toUpperCase();
  let cls = 'bg-slate-700/40 text-slate-300 border-slate-600/40';
  if (upper.includes('ПЗ')) cls = 'bg-emerald-500/20 text-emerald-400 border-emerald-500/40';
  else if (upper.includes('ЛК')) cls = 'bg-amber-500/20 text-amber-300 border-amber-500/40';
  else if (upper.includes('ЛР')) cls = 'bg-sky-500/20 text-sky-300 border-sky-500/40';
  return (
    <span className={`px-1.5 py-0.5 rounded-md text-[10px] font-extrabold border tracking-wide shrink-0 ${cls}`}>
      {type}
    </span>
  );
}

export default function App() {
  const [activeTab, setActiveTab] = useState('home');
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [toast, setToast] = useState(null);

  const [user, setUser] = useState(null);
  const [isTelegram, setIsTelegram] = useState(false);
  const [groupName, setGroupName] = useState("С(ПГС)-б-о 261 АСиА");

  // Пароль старосты
  const [showLoginModal, setShowLoginModal] = useState(false);
  const [adminPasswordInput, setAdminPasswordInput] = useState('');
  const [loginLoading, setLoginLoading] = useState(false);

  // Вход по ФИО и Гость
  const [fioInput, setFioInput] = useState('');
  const [fioSaving, setFioSaving] = useState(false);
  const [authNotFoundMsg, setAuthNotFoundMsg] = useState('');
  const [showEditMyNameModal, setShowEditMyNameModal] = useState(false);
  const [myNewName, setMyNewName] = useState('');

  // Расписание и предметы
  const [selectedDate, setSelectedDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [scheduleItems, setScheduleItems] = useState([]);
  const [subjects, setSubjects] = useState([]);
  const [kfuSyncing, setKfuSyncing] = useState(false);

  // Журнал, прогулы, заявки, ЧС, список группы
  const [journalView, setJournalView] = useState('table'); // table | stats | requests
  const [journalData, setJournalData] = useState({ pairs: [] });
  const [absenceThreshold, setAbsenceThreshold] = useState(5);
  const [statsData, setStatsData] = useState({ stats: [] });
  const [allUsers, setAllUsers] = useState([]);
  const [authRequests, setAuthRequests] = useState([]);
  const [linkTargetMap, setLinkTargetMap] = useState({});

  // Личный аудит студента
  const [myAudit, setMyAudit] = useState(null);

  // Модалки старосты (студент, импорт, меню ⋮, @usernames)
  const [showAddStudentModal, setShowAddStudentModal] = useState(false);
  const [newStudentFio, setNewStudentFio] = useState('');
  const [showImportModal, setShowImportModal] = useState(false);
  const [importLines, setImportLines] = useState('');
  const [showUsernamesModal, setShowUsernamesModal] = useState(false);
  const [managingStudent, setManagingStudent] = useState(null);
  const [editStudentFio, setEditStudentFio] = useState('');
  const [deputyHours, setDeputyHours] = useState(24);

  // База знаний
  const [materials, setMaterials] = useState([]);
  const [selectedCategory, setSelectedCategory] = useState("Все");
  const [selectedSubjectFilter, setSelectedSubjectFilter] = useState("all");
  const [searchQuery, setSearchQuery] = useState("");

  // Модалки расписания и мультизагрузки
  const [showScheduleModal, setShowScheduleModal] = useState(false);
  const [editingSchedule, setEditingSchedule] = useState(null);
  const [scheduleForm, setScheduleForm] = useState({
    subject_id: '', date: new Date().toISOString().slice(0, 10),
    time_start: '08:30', time_end: '10:00', room: '', lesson_type: 'ПЗ', homework_text: '', notify: true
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
  const isGuest = effRole === 'guest';
  const isBlocked = effRole === 'blocked';

  useEffect(() => {
    initTelegram();
    const tg = getTelegramWebApp();
    setIsTelegram(Boolean(tg && tg.initData));
    loadInitialData();
  }, []);

  const loadInitialData = async () => {
    try {
      setLoading(true);
      const [cfg, meData, subjData] = await Promise.all([
        api.getConfig().catch(() => ({ group_name: "С(ПГС)-б-о 261 АСиА" })),
        api.getMe().catch(() => ({ user: null })),
        api.getSubjects().catch(() => [])
      ]);

      if (cfg?.group_name) setGroupName(cfg.group_name);
      if (meData?.user) setUser(meData.user);
      setSubjects(subjData || []);

      const todayStr = new Date().toISOString().slice(0, 10);
      await loadSchedule(todayStr);

      const r = meData?.user?.effective_role || meData?.user?.role;
      if (r === 'admin' || r === 'deputy') {
        await Promise.all([loadJournal(todayStr), loadAdminExtras(r === 'admin')]);
      } else if (meData?.user && !meData.user.is_guest) {
        await loadMyAudit();
      }
    } catch (err) {
      console.error(err);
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
        const reqs = await api.getAuthRequests();
        setAuthRequests(reqs || []);
      }
    } catch {
      // ignore
    }
  };

  const loadSchedule = async (dateStr) => {
    try {
      const res = await api.getSchedule(dateStr);
      setScheduleItems(res.items || []);
    } catch (err) {
      console.error(err);
    }
  };

  const loadJournal = async (dateStr) => {
    try {
      const res = await api.getJournal({ date: dateStr });
      setJournalData(res);
    } catch (err) {
      console.error(err);
    }
  };

  const loadStats = async (thresh = absenceThreshold) => {
    try {
      const res = await api.getAttendanceStats(thresh);
      setStatsData(res);
    } catch (err) {
      console.error(err);
    }
  };

  const loadMyAudit = async () => {
    try {
      const res = await api.getMyAudit();
      setMyAudit(res);
    } catch (err) {
      console.error(err);
    }
  };

  const loadMaterials = async () => {
    try {
      const res = await api.getMaterials();
      setMaterials(res || []);
    } catch (err) {
      console.error(err);
    }
  };

  const handleRefresh = async () => {
    setRefreshing(true);
    try {
      const meData = await api.getMe().catch(() => null);
      if (meData?.user) setUser(meData.user);
      const r = meData?.user?.effective_role || meData?.user?.role;
      await loadSchedule(selectedDate);
      if (r === 'admin' || r === 'deputy') {
        await loadJournal(selectedDate);
        if (journalView === 'stats') await loadStats(absenceThreshold);
        await loadAdminExtras(r === 'admin');
      } else {
        await loadMyAudit();
      }
      if (activeTab === 'knowledge') await loadMaterials();
      showToast('Данные обновлены', 'success');
    } catch {
      showToast('Не удалось обновить', 'error');
    } finally {
      setRefreshing(false);
    }
  };

  useEffect(() => {
    if (!user) return;
    if (activeTab === 'home') {
      loadSchedule(selectedDate);
      if (canEditAttendance) loadJournal(selectedDate);
      else if (!isGuest) loadMyAudit();
    } else if (activeTab === 'schedule') {
      loadSchedule(selectedDate);
    } else if (activeTab === 'journal') {
      if (canEditAttendance) {
        if (journalView === 'table') loadJournal(selectedDate);
        else if (journalView === 'stats') loadStats(absenceThreshold);
        else loadAdminExtras(isAdmin);
      } else {
        loadMyAudit();
      }
    } else if (activeTab === 'knowledge') {
      loadMaterials();
    }
  }, [activeTab, selectedDate, journalView, effRole]);

  // Авторизация / ФИО
  const handleSaveProfile = async (e) => {
    e.preventDefault();
    if (fioInput.trim().length < 2) return;
    try {
      setFioSaving(true);
      setAuthNotFoundMsg('');
      const res = await api.setProfile(fioInput.trim());
      if (res.status === 'matched') {
        setUser(res.user);
        showToast(res.message || '✅ Добро пожаловать!', 'success');
        await handleRefresh();
      } else if (res.status === 'not_found') {
        setAuthNotFoundMsg(res.message);
      }
    } catch (err) {
      showToast(err.message || 'Ошибка проверки ФИО', 'error');
    } finally {
      setFioSaving(false);
    }
  };

  const handleEnterGuest = async () => {
    try {
      const res = await api.enterGuest();
      setUser(res.user);
      setAuthNotFoundMsg('');
      showToast('👁 Вы вошли в режиме гостя (только просмотр)', 'info');
    } catch (err) {
      showToast(err.message || 'Ошибка', 'error');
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
      showToast(err.message || 'Ошибка обновления', 'error');
    }
  };

  const handleAdminLogin = async (e) => {
    e.preventDefault();
    try {
      setLoginLoading(true);
      const res = await api.adminLogin(adminPasswordInput.trim());
      setUser(res.user);
      setShowLoginModal(false);
      setAdminPasswordInput('');
      showToast('👑 Режим старосты активирован!', 'success');
      await loadAdminExtras(true);
      await loadJournal(selectedDate);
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
      showToast('🔒 Режим старосты выключен', 'info');
      await loadMyAudit();
    } catch {
      showToast('Ошибка выхода', 'error');
    }
  };

  // Отметки
  const handleQuickAttendance = async (scheduleId, statusKey) => {
    if (isGuest) {
      showToast('В режиме гостя отметки недоступны', 'warning');
      return;
    }
    try {
      await api.quickAttendance(scheduleId, statusKey);
      setScheduleItems(prev => prev.map(item => item.id === scheduleId ? { ...item, my_status: statusKey } : item));
      if (canEditAttendance) await loadJournal(selectedDate);
      else await loadMyAudit();
      showToast(`Отметка: ${ATTENDANCE_CONFIG[statusKey]?.label}`, 'success');
    } catch (err) {
      showToast(err.message || 'Ошибка отметки', 'error');
    }
  };

  const handleJournalStatusChange = async (scheduleId, userId, newStatus) => {
    if (!canEditAttendance) return;
    try {
      await api.updateJournal([{ schedule_id: scheduleId, user_id: userId, status: newStatus }]);
      setJournalData(prev => ({
        ...prev,
        pairs: (prev.pairs || []).map(p =>
          p.schedule_id === scheduleId
            ? { ...p, students: p.students.map(s => s.user_id === userId ? { ...s, status: newStatus } : s) }
            : p
        )
      }));
      showToast('Отметка сохранена', 'success');
    } catch {
      showToast('Ошибка сохранения', 'error');
    }
  };

  // Управление студентами (староста)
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
      showToast(err.message || 'Ошибка добавления', 'error');
    }
  };

  const handleBulkImport = async (e) => {
    e.preventDefault();
    if (!importLines.trim()) return;
    try {
      const res = await api.importStudents(importLines);
      setImportLines('');
      setShowImportModal(false);
      showToast(`✅ Добавлено студентов: ${res.added}`, 'success');
      await Promise.all([loadJournal(selectedDate), loadAdminExtras(true)]);
    } catch (err) {
      showToast(err.message || 'Ошибка импорта', 'error');
    }
  };

  const handleUpdateManagedStudent = async (payload) => {
    if (!managingStudent) return;
    try {
      await api.updateStudent(managingStudent.user_id || managingStudent.id, payload);
      showToast('✅ Профиль обновлён', 'success');
      setManagingStudent(null);
      await Promise.all([loadJournal(selectedDate), loadAdminExtras(true)]);
    } catch (err) {
      showToast(err.message || 'Ошибка обновления', 'error');
    }
  };

  const handleDeleteManagedStudent = async () => {
    if (!managingStudent) return;
    if (!window.confirm(`Удалить ${managingStudent.full_name} полностью?`)) return;
    try {
      await api.deleteUser(managingStudent.user_id || managingStudent.id);
      showToast('Студент удалён', 'info');
      setManagingStudent(null);
      await Promise.all([loadJournal(selectedDate), loadAdminExtras(true)]);
    } catch (err) {
      showToast(err.message || 'Ошибка удаления', 'error');
    }
  };

  const handleResolveRequest = async (reqId, action, targetId = null, fio = null) => {
    try {
      await api.resolveAuthRequest(reqId, { action, target_user_id: targetId, full_name: fio });
      showToast('✅ Заявка обработана', 'success');
      await Promise.all([loadAdminExtras(true), loadJournal(selectedDate)]);
    } catch (err) {
      showToast(err.message || 'Ошибка обработки', 'error');
    }
  };

  // Расписание и материалы
  const handleKfuSync = async () => {
    if (kfuSyncing) return;
    setKfuSyncing(true);
    try {
      const res = await api.syncKfuSchedule();
      showToast(`✅ КФУ: загружено ${res.total} пар`, 'success');
      await loadSchedule(selectedDate);
    } catch (err) {
      showToast(err.message || 'Ошибка синхронизации с cfuv.ru', 'error');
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
      showToast('✅ Расписание сохранено', 'success');
      await loadSchedule(selectedDate);
    } catch (err) {
      showToast(err.message || 'Ошибка сохранения', 'error');
    }
  };

  const handleUploadMaterialsBatch = async (e) => {
    e.preventDefault();
    if (!materialForm.files || materialForm.files.length === 0) {
      showToast('Выберите хотя бы один файл', 'warning');
      return;
    }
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

  const currentPair = useMemo(() => (scheduleItems && scheduleItems.length > 0 ? scheduleItems[0] : null), [scheduleItems]);

  const currentPairCounters = useMemo(() => {
    const counts = { present: 0, late: 0, absent: 0, unknown: 0 };
    if (!currentPair || !journalData?.pairs) return counts;
    const pair = journalData.pairs.find(p => p.schedule_id === currentPair.id);
    if (!pair?.students) return counts;
    pair.students.forEach(s => {
      if (s.status === 'present') counts.present++;
      else if (s.status === 'late') counts.late++;
      else if (s.status === 'absent') counts.absent++;
      else counts.unknown++;
    });
    return counts;
  }, [currentPair, journalData]);

  const filteredMaterials = useMemo(() => {
    return materials.filter(m => {
      const okCat = selectedCategory === "Все" || m.category === selectedCategory;
      const okSub = selectedSubjectFilter === "all" || String(m.subject_id) === String(selectedSubjectFilter);
      const okQ = !searchQuery || m.title.toLowerCase().includes(searchQuery.toLowerCase()) || m.subject_name.toLowerCase().includes(searchQuery.toLowerCase());
      return okCat && okSub && okQ;
    });
  }, [materials, selectedCategory, selectedSubjectFilter, searchQuery]);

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

  const inactiveRoster = allUsers.filter(u => !u.is_active && !u.is_blocked);
  const blockedUsers = allUsers.filter(u => u.is_blocked);
  const activeRoster = allUsers.filter(u => !u.is_blocked);

  return (
    <div className="min-h-screen bg-[#080c15] text-slate-100 flex flex-col pb-24 select-none">
      {isGuest && (
        <div className="bg-amber-950/70 border-b border-amber-700/40 px-4 py-2 text-[11px] flex items-center justify-between text-amber-200">
          <span className="flex items-center gap-1.5"><Eye className="w-3.5 h-3.5" /> Режим гостя (только просмотр)</span>
          <button onClick={() => setUser(prev => ({ ...prev, profile_completed: false }))} className="underline font-semibold">
            Ввести ФИО
          </button>
        </div>
      )}

      {/* Шапка */}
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
              <button
                onClick={() => { setActiveTab('journal'); setJournalView('requests'); }}
                className="relative p-2 rounded-xl bg-rose-500/20 text-rose-300 border border-rose-500/40"
                title="Новые заявки на вход"
              >
                <Bell className="w-4 h-4 animate-bounce" />
                <span className="absolute -top-1 -right-1 w-4 h-4 bg-rose-500 text-white text-[9px] font-bold rounded-full flex items-center justify-center">
                  {authRequests.length}
                </span>
              </button>
            )}

            <button
              onClick={async () => {
                const res = await api.toggleNotify();
                setUser(prev => ({ ...prev, notify_enabled: res.notify_enabled }));
                showToast(res.notify_enabled ? '🔔 Уведомления включены' : '🔕 Уведомления выключены');
              }}
              className={`p-2 rounded-xl border ${user?.notify_enabled ? 'bg-indigo-600/20 text-indigo-300 border-indigo-500/30' : 'bg-slate-800/40 text-slate-400 border-slate-700/50'}`}
            >
              {user?.notify_enabled ? <Bell className="w-4 h-4" /> : <BellOff className="w-4 h-4" />}
            </button>

            <button onClick={handleRefresh} disabled={refreshing} className={`p-2 rounded-xl bg-slate-800/40 border border-slate-700/50 text-slate-300 ${refreshing ? 'animate-spin' : ''}`}>
              <RefreshCw className="w-4 h-4" />
            </button>

            {isAdmin ? (
              <button onClick={handleAdminLogout} className="px-2.5 py-1.5 rounded-xl bg-amber-500/15 text-amber-300 border border-amber-500/30 text-xs font-semibold flex items-center gap-1">
                <Lock className="w-3.5 h-3.5" /> Выйти
              </button>
            ) : (
              <button onClick={() => { setAdminPasswordInput(''); setShowLoginModal(true); }} className="px-2.5 py-1.5 rounded-xl bg-indigo-600/20 text-indigo-300 border border-indigo-500/40 text-xs font-semibold flex items-center gap-1">
                <KeyRound className="w-3.5 h-3.5" /> Вход
              </button>
            )}
          </div>
        </div>
      </header>

      <main className="flex-1 px-4 pt-4 space-y-5 max-w-lg mx-auto w-full">
        {/* ================= 1. ГЛАВНАЯ ================= */}
        {activeTab === 'home' && (
          <div className="space-y-5 animate-fadeIn">
            <div className="glass-panel rounded-2xl p-4 border border-indigo-500/20">
              <div className="flex items-center justify-between mb-2">
                <span className="text-xs font-medium text-indigo-300 uppercase tracking-wider flex items-center gap-1.5">
                  <Clock className="w-3.5 h-3.5" />
                  {currentPair ? 'Текущая / Ближайшая пара' : 'Пар на сегодня нет'}
                </span>
                {currentPair && (
                  <span className="text-xs font-bold px-2 py-0.5 rounded-full bg-indigo-500/20 text-indigo-300 border border-indigo-500/30">
                    {currentPair.time_start} - {currentPair.time_end}
                  </span>
                )}
              </div>

              {currentPair ? (
                <div>
                  <div className="flex items-center justify-between gap-2 mb-1">
                    <h3 className="text-base font-bold text-white">{currentPair.subject_name}</h3>
                    <LessonTypeBadge type={currentPair.lesson_type} />
                  </div>
                  <p className="text-xs text-slate-400 mb-3">
                    🚪 Ауд. <b>{currentPair.room || 'Не указана'}</b> • 📅 {currentPair.date}
                  </p>

                  {canEditAttendance && (
                    <div className="grid grid-cols-4 gap-1.5 mb-3.5">
                      <div className="p-2 rounded-xl bg-emerald-500/10 border border-emerald-500/20 text-center">
                        <span className="text-[10px] text-emerald-400 block">На паре</span>
                        <span className="text-sm font-bold text-emerald-300">{currentPairCounters.present}</span>
                      </div>
                      <div className="p-2 rounded-xl bg-amber-500/10 border border-amber-500/20 text-center">
                        <span className="text-[10px] text-amber-400 block">Опаздывают</span>
                        <span className="text-sm font-bold text-amber-300">{currentPairCounters.late}</span>
                      </div>
                      <div className="p-2 rounded-xl bg-rose-500/10 border border-rose-500/20 text-center">
                        <span className="text-[10px] text-rose-400 block">Не придут</span>
                        <span className="text-sm font-bold text-rose-300">{currentPairCounters.absent}</span>
                      </div>
                      <div className="p-2 rounded-xl bg-slate-800/50 border border-slate-700/40 text-center">
                        <span className="text-[10px] text-slate-400 block">Молчат</span>
                        <span className="text-sm font-bold text-slate-300">{currentPairCounters.unknown}</span>
                      </div>
                    </div>
                  )}

                  {currentPair.homework_text && (
                    <div className="p-2.5 rounded-xl bg-slate-900/60 border border-slate-800 text-xs text-slate-300 mb-3">
                      <span className="text-amber-400 font-semibold block mb-0.5">📝 Задание:</span>
                      {currentPair.homework_text}
                    </div>
                  )}

                  {!isGuest && (
                    <div className="border-t border-white/5 pt-3">
                      <span className="text-[11px] text-slate-400 block mb-2">Твоя отметка перед парой:</span>
                      <div className="grid grid-cols-4 gap-2">
                        {[
                          { key: 'present', label: 'На паре', icon: CheckCircle2 },
                          { key: 'late', label: 'Опаздываю', icon: Clock },
                          { key: 'absent', label: 'Не приду', icon: XCircle },
                          { key: 'excused', label: 'Уваж.', icon: AlertTriangle }
                        ].map(item => {
                          const isCurrent = currentPair.my_status === item.key;
                          const Icon = item.icon;
                          return (
                            <button
                              key={item.key}
                              onClick={() => handleQuickAttendance(currentPair.id, item.key)}
                              className={`p-2 rounded-xl flex flex-col items-center gap-1 border text-[10px] font-semibold ${
                                isCurrent ? ATTENDANCE_CONFIG[item.key].color + ' shadow' : 'bg-slate-900/50 border-slate-800 text-slate-400'
                              }`}
                            >
                              <Icon className="w-4 h-4" />
                              {item.label}
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  )}
                </div>
              ) : (
                <div className="text-center py-6 text-slate-400">
                  <BookOpen className="w-8 h-8 mx-auto mb-2 text-slate-600" />
                  <p className="text-sm">Занятий на сегодня нет</p>
                </div>
              )}
            </div>

            <div className="grid grid-cols-2 gap-3">
              <button onClick={() => setActiveTab('journal')} className="glass-panel-interactive rounded-2xl p-3.5 text-left flex items-start gap-3">
                <div className="p-2.5 rounded-xl bg-indigo-500/20 text-indigo-400 border border-indigo-500/30">
                  {canEditAttendance ? <ClipboardList className="w-5 h-5" /> : <BarChart3 className="w-5 h-5" />}
                </div>
                <div>
                  <h4 className="text-sm font-bold text-white">{canEditAttendance ? 'Журнал' : 'Мой аудит'}</h4>
                  <p className="text-[11px] text-slate-400 mt-0.5">{canEditAttendance ? 'Отметки группы' : 'Статистика и профиль'}</p>
                </div>
              </button>

              <button onClick={() => setActiveTab('schedule')} className="glass-panel-interactive rounded-2xl p-3.5 text-left flex items-start gap-3">
                <div className="p-2.5 rounded-xl bg-amber-500/20 text-amber-400 border border-amber-500/30"><Calendar className="w-5 h-5" /></div>
                <div>
                  <h4 className="text-sm font-bold text-white">Расписание</h4>
                  <p className="text-[11px] text-slate-400 mt-0.5">Пары и ДЗ</p>
                </div>
              </button>

              <button onClick={() => setActiveTab('knowledge')} className="glass-panel-interactive rounded-2xl p-3.5 text-left flex items-start gap-3">
                <div className="p-2.5 rounded-xl bg-sky-500/20 text-sky-400 border border-sky-500/30"><FolderGit2 className="w-5 h-5" /></div>
                <div>
                  <h4 className="text-sm font-bold text-white">База знаний</h4>
                  <p className="text-[11px] text-slate-400 mt-0.5">Конспекты и файлы</p>
                </div>
              </button>

              {canEditAttendance ? (
                <button onClick={api.downloadExportExcel} className="glass-panel-interactive rounded-2xl p-3.5 text-left flex items-start gap-3">
                  <div className="p-2.5 rounded-xl bg-emerald-500/20 text-emerald-400 border border-emerald-500/30"><Download className="w-5 h-5" /></div>
                  <div>
                    <h4 className="text-sm font-bold text-white">Отчёт .xlsx</h4>
                    <p className="text-[11px] text-slate-400 mt-0.5">Выгрузка в Excel</p>
                  </div>
                </button>
              ) : (
                <button onClick={() => setActiveTab('journal')} className="glass-panel-interactive rounded-2xl p-3.5 text-left flex items-start gap-3">
                  <div className="p-2.5 rounded-xl bg-emerald-500/20 text-emerald-400 border border-emerald-500/30"><UserCheck className="w-5 h-5" /></div>
                  <div>
                    <h4 className="text-sm font-bold text-white">Кабинет</h4>
                    <p className="text-[11px] text-slate-400 mt-0.5">Профиль и имя</p>
                  </div>
                </button>
              )}
            </div>

            {/* Профиль карточка */}
            <div className="glass-panel rounded-2xl p-4 border border-white/5 flex items-center justify-between">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-indigo-600/30 border border-indigo-500/40 flex items-center justify-center text-indigo-300 font-bold">261</div>
                <div>
                  <div className="flex items-center gap-1.5">
                    <span className={`w-2 h-2 rounded-full ${user?.is_active ? 'bg-emerald-400' : 'bg-slate-500'}`} />
                    <span className="text-[10px] text-slate-400 uppercase font-semibold">{user?.is_active ? 'Активен' : 'Неактивен'}</span>
                  </div>
                  <p className="text-xs text-white font-bold">{user?.full_name}</p>
                </div>
              </div>
              <div className="text-right">
                <span className="text-[10px] text-slate-400 block">Статус:</span>
                <span className="text-xs font-semibold text-amber-300">
                  {effRole === 'admin' ? '👑 Староста' : effRole === 'deputy' ? '🛡 Зам. старосты' : effRole === 'guest' ? '👁 Гость' : '🎓 Студент'}
                </span>
              </div>
            </div>
          </div>
        )}

        {/* ================= 2. ЖУРНАЛ (ДЛЯ СТАРОСТЫ/ЗАМА) ИЛИ МОЙ АУДИТ (ДЛЯ СТУДЕНТА) ================= */}
        {activeTab === 'journal' && (
          canEditAttendance ? (
            <div className="space-y-4 animate-fadeIn">
              <div className={`p-1 rounded-2xl bg-slate-900/80 border border-slate-800 grid ${isAdmin ? 'grid-cols-3' : 'grid-cols-2'}`}>
                <button onClick={() => setJournalView('table')} className={`py-2 text-xs font-bold rounded-xl ${journalView === 'table' ? 'bg-indigo-600 text-white' : 'text-slate-400'}`}>
                  Журнал
                </button>
                <button onClick={() => setJournalView('stats')} className={`py-2 text-xs font-bold rounded-xl ${journalView === 'stats' ? 'bg-indigo-600 text-white' : 'text-slate-400'}`}>
                  Прогулы
                </button>
                {isAdmin && (
                  <button onClick={() => setJournalView('requests')} className={`py-2 text-xs font-bold rounded-xl flex items-center justify-center gap-1 ${journalView === 'requests' ? 'bg-indigo-600 text-white' : 'text-slate-400'}`}>
                    Заявки & ЧС {authRequests.length > 0 && <span className="px-1.5 bg-rose-500 text-white rounded-full text-[10px]">{authRequests.length}</span>}
                  </button>
                )}
              </div>

              {journalView === 'table' && (
                <div className="space-y-4">
                  <div className="flex items-center gap-2 flex-wrap">
                    <input type="date" value={selectedDate} onChange={(e) => setSelectedDate(e.target.value)} className="flex-1 bg-slate-900/90 border border-slate-800 rounded-xl px-3 py-2 text-xs text-white" />
                    <button onClick={() => setSelectedDate(new Date().toISOString().slice(0, 10))} className="px-3 py-2 bg-slate-800 text-slate-300 rounded-xl text-xs font-medium">Сегодня</button>
                    {isAdmin && (
                      <>
                        <button onClick={() => setShowUsernamesModal(true)} className="px-2.5 py-2 bg-slate-800 text-indigo-300 border border-indigo-500/30 rounded-xl text-xs font-bold flex items-center gap-1" title="Юзернеймы и статусы">
                          <AtSign className="w-3.5 h-3.5" /> ники
                        </button>
                        <button onClick={() => setShowAddStudentModal(true)} className="px-2.5 py-2 bg-indigo-600 text-white rounded-xl text-xs font-bold flex items-center gap-1">
                          <Plus className="w-3.5 h-3.5" /> Студент
                        </button>
                        <button onClick={() => setShowImportModal(true)} className="px-2.5 py-2 bg-emerald-600/20 text-emerald-300 border border-emerald-500/30 rounded-xl text-xs font-bold">
                          Список
                        </button>
                      </>
                    )}
                  </div>

                  {journalData.pairs?.length > 0 ? journalData.pairs.map(pair => (
                    <div key={pair.schedule_id} className="glass-panel rounded-2xl p-4 border border-white/5 space-y-3">
                      <div className="flex items-center justify-between border-b border-white/5 pb-2">
                        <div>
                          <span className="text-[11px] font-bold text-indigo-400">{pair.time_start} - {pair.time_end}</span>
                          <div className="flex items-center gap-2">
                            <h4 className="text-sm font-bold text-white">{pair.subject_name}</h4>
                            <LessonTypeBadge type={pair.lesson_type} />
                          </div>
                        </div>
                        <span className="text-xs text-slate-400">Ауд. {pair.room || '—'}</span>
                      </div>

                      <div className="space-y-2">
                        {pair.students.map((st, idx) => (
                          <div key={st.user_id} className="flex items-center justify-between p-2 rounded-xl bg-slate-900/40 border border-slate-800/60 gap-2">
                            <div className="flex items-center gap-2 min-w-0">
                              <span className="text-[11px] text-slate-500 font-mono w-5">{idx + 1}.</span>
                              <span className={`w-2 h-2 rounded-full shrink-0 ${st.is_active ? 'bg-emerald-400' : 'bg-slate-600'}`} title={st.is_active ? 'Заходил в бота' : 'Ещё не заходил'} />
                              <span className="text-xs font-medium text-slate-200 truncate">{st.full_name}</span>
                              {st.effective_role === 'deputy' && <span className="text-[9px] px-1.5 py-0.5 rounded bg-indigo-500/20 text-indigo-300">Зам</span>}
                            </div>

                            <div className="flex items-center gap-1 shrink-0">
                              {['present', 'late', 'absent', 'excused'].map(sk => {
                                const c = ATTENDANCE_CONFIG[sk];
                                return (
                                  <button
                                    key={sk}
                                    onClick={() => handleJournalStatusChange(pair.schedule_id, st.user_id, sk)}
                                    className={`w-7 h-7 rounded-lg text-xs font-bold ${st.status === sk ? c.btnColor : 'bg-slate-800/80 text-slate-400'}`}
                                  >
                                    {c.short}
                                  </button>
                                );
                              })}
                              {isAdmin && (
                                <button
                                  onClick={() => { setManagingStudent(st); setEditStudentFio(st.full_name); }}
                                  className="p-1 text-slate-400 hover:text-white"
                                >
                                  <MoreVertical className="w-4 h-4" />
                                </button>
                              )}
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>
                  )) : (
                    <div className="text-center py-10 text-slate-400 glass-panel rounded-2xl p-6 text-sm">На этот день пар нет</div>
                  )}
                </div>
              )}

              {journalView === 'stats' && (
                <div className="space-y-4">
                  <div className="glass-panel rounded-2xl p-4 border border-white/5 space-y-3">
                    <div className="flex items-center justify-between">
                      <div>
                        <h3 className="text-sm font-bold text-white">Порог пропусков: {absenceThreshold}</h3>
                      </div>
                      <button onClick={api.downloadExportExcel} className="px-3 py-1.5 rounded-xl bg-emerald-600 text-white text-xs font-bold flex items-center gap-1">
                        <Download className="w-3.5 h-3.5" /> Excel
                      </button>
                    </div>
                    <input type="range" min="1" max="20" value={absenceThreshold} onChange={(e) => { const v = Number(e.target.value); setAbsenceThreshold(v); loadStats(v); }} className="w-full accent-indigo-500" />
                  </div>

                  {statsData.stats?.map((st, idx) => (
                    <div key={st.user_id} className={`glass-panel rounded-2xl p-3.5 border ${st.is_risk ? 'border-rose-500/40' : 'border-white/5'}`}>
                      <div className="flex items-center justify-between mb-2">
                        <span className="text-xs font-bold text-white">{idx + 1}. {st.full_name} {st.is_risk && <span className="ml-1 px-1.5 py-0.5 rounded bg-rose-500/20 text-rose-400 text-[10px]">На грани</span>}</span>
                        <span className="text-xs font-bold text-emerald-400">{st.attendance_percent}%</span>
                      </div>
                      <div className="w-full h-1.5 bg-slate-800 rounded-full overflow-hidden mb-2">
                        <div className="h-full bg-indigo-500 rounded-full" style={{ width: `${st.attendance_percent}%` }} />
                      </div>
                      <div className="flex justify-between text-[11px] text-slate-400">
                        <span>П: <b className="text-emerald-400">{st.present_count}</b></span>
                        <span>О: <b className="text-amber-400">{st.late_count}</b></span>
                        <span>Н: <b className="text-rose-400">{st.absent_count}</b></span>
                        <span>У: <b className="text-sky-400">{st.excused_count}</b></span>
                      </div>
                    </div>
                  ))}
                </div>
              )}

              {journalView === 'requests' && isAdmin && (
                <div className="space-y-4">
                  <div className="glass-panel rounded-2xl p-4 border border-white/5 space-y-3">
                    <h3 className="text-sm font-bold text-white flex items-center gap-2"><Bell className="w-4 h-4 text-indigo-400" /> Заявки на вход ({authRequests.length})</h3>
                    {authRequests.length === 0 ? (
                      <p className="text-xs text-slate-400">Новых заявок нет</p>
                    ) : authRequests.map(req => (
                      <div key={req.id} className="p-3 rounded-xl bg-slate-900/70 border border-slate-800 space-y-2 text-xs">
                        <div className="flex justify-between">
                          <span className="font-bold text-white">Ввёл: {req.entered_fio}</span>
                          <span className="text-indigo-400">@{req.username || `ID ${req.telegram_id}`}</span>
                        </div>
                        <select
                          value={linkTargetMap[req.id] || ''}
                          onChange={(e) => setLinkTargetMap({ ...linkTargetMap, [req.id]: Number(e.target.value) })}
                          className="w-full bg-slate-950 border border-slate-700 rounded-lg p-2 text-white"
                        >
                          <option value="">-- Выберите одногруппника из списка (если узнали) --</option>
                          {inactiveRoster.map(u => <option key={u.id} value={u.id}>{u.full_name}</option>)}
                        </select>
                        <div className="grid grid-cols-2 gap-1.5">
                          <button
                            disabled={!linkTargetMap[req.id]}
                            onClick={() => handleResolveRequest(req.id, 'approve_link', linkTargetMap[req.id])}
                            className="py-1.5 rounded-lg bg-emerald-600 disabled:opacity-40 text-white font-bold"
                          >
                            Привязать к выбранному
                          </button>
                          <button onClick={() => handleResolveRequest(req.id, 'approve_new', null, req.entered_fio)} className="py-1.5 rounded-lg bg-indigo-600 text-white font-bold">
                            Добавить как нового
                          </button>
                          <button onClick={() => handleResolveRequest(req.id, 'guest')} className="py-1.5 rounded-lg bg-slate-700 text-slate-200 font-semibold">
                            В режим гостя
                          </button>
                          <button onClick={() => handleResolveRequest(req.id, 'block')} className="py-1.5 rounded-lg bg-rose-600/80 text-white font-semibold">
                            В чёрный список
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>

                  <div className="glass-panel rounded-2xl p-4 border border-rose-500/20 space-y-3">
                    <h3 className="text-sm font-bold text-rose-300 flex items-center gap-2"><Ban className="w-4 h-4" /> Чёрный список ({blockedUsers.length})</h3>
                    {blockedUsers.length === 0 ? (
                      <p className="text-xs text-slate-400">Чёрный список пуст</p>
                    ) : blockedUsers.map(bu => (
                      <div key={bu.id} className="flex items-center justify-between p-2.5 rounded-xl bg-slate-900/60 border border-slate-800 text-xs">
                        <div>
                          <p className="font-bold text-white">{bu.full_name}</p>
                          <span className="text-slate-400">@{bu.username || bu.telegram_id}</span>
                        </div>
                        <button
                          onClick={async () => { await api.updateStudent(bu.id, { is_blocked: false }); showToast('Разблокирован'); loadAdminExtras(true); }}
                          className="px-3 py-1 rounded-lg bg-emerald-600/20 text-emerald-300 border border-emerald-500/30 font-semibold"
                        >
                          Разблокировать
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          ) : (
            /* ЛИЧНЫЙ КАБИНЕТ И РАСШИРЕННЫЙ АУДИТ СТУДЕНТА */
            <div className="space-y-4 animate-fadeIn">
              {/* Карточка личного кабинета */}
              <div className="glass-panel rounded-2xl p-4 border border-indigo-500/25 space-y-3">
                <div className="flex items-center justify-between">
                  <div>
                    <span className="text-[10px] uppercase tracking-wider text-indigo-400 font-bold">Личный кабинет студента</span>
                    <h3 className="text-base font-bold text-white mt-0.5">{user?.full_name}</h3>
                    <div className="flex items-center gap-2 text-xs text-slate-400 mt-1">
                      <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${user?.is_active ? 'bg-emerald-500/20 text-emerald-300' : 'bg-slate-700 text-slate-300'}`}>
                        {user?.is_active ? '🟢 Активен' : '⚪ Неактивен'}
                      </span>
                      {user?.username && <span>@{user.username}</span>}
                    </div>
                  </div>
                  {!isGuest && (
                    <button
                      onClick={() => { setMyNewName(user?.full_name || ''); setShowEditMyNameModal(true); }}
                      className="p-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-indigo-300 border border-slate-700"
                      title="Редактировать своё имя"
                    >
                      <Edit2 className="w-4 h-4" />
                    </button>
                  )}
                </div>
              </div>

              {isGuest ? (
                <div className="glass-panel rounded-2xl p-6 text-center space-y-2 text-slate-400 text-xs">
                  <Eye className="w-8 h-8 mx-auto text-amber-400" />
                  <p className="font-semibold text-white text-sm">Вы в режиме гостя</p>
                  <p>Статистика посещаемости доступна только студентам группы {groupName}.</p>
                </div>
              ) : myAudit && (
                <>
                  {/* Круговая диаграмма + показатели */}
                  <div className="glass-panel rounded-2xl p-4 border border-white/5 space-y-4">
                    <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300 flex items-center gap-1.5">
                      <BarChart3 className="w-4 h-4 text-indigo-400" /> Мой аудит посещаемости
                    </h3>

                    <div className="flex items-center gap-5">
                      {(() => {
                        const s = myAudit.summary;
                        const tot = Math.max(s.total, 1);
                        const p1 = (s.present / tot) * 100;
                        const p2 = p1 + (s.late / tot) * 100;
                        const p3 = p2 + (s.absent / tot) * 100;
                        const bg = s.total === 0
                          ? '#1e293b'
                          : `conic-gradient(#10b981 0% ${p1}%, #f59e0b ${p1}% ${p2}%, #f43f5e ${p2}% ${p3}%, #0ea5e9 ${p3}% 100%)`;
                        return (
                          <div className="relative w-24 h-24 rounded-full flex items-center justify-center shrink-0" style={{ background: bg }}>
                            <div className="w-16 h-16 rounded-full bg-[#0d1322] flex flex-col items-center justify-center">
                              <span className="text-base font-extrabold text-white">{s.percent}%</span>
                            </div>
                          </div>
                        );
                      })()}

                      <div className="grid grid-cols-2 gap-2 flex-1 text-xs">
                        <div className="p-2 rounded-xl bg-emerald-500/10 border border-emerald-500/20">
                          <span className="text-[10px] text-emerald-400 block">На парах</span>
                          <b className="text-white text-sm">{myAudit.summary.present}</b>
                        </div>
                        <div className="p-2 rounded-xl bg-amber-500/10 border border-amber-500/20">
                          <span className="text-[10px] text-amber-400 block">Опоздал</span>
                          <b className="text-white text-sm">{myAudit.summary.late}</b>
                        </div>
                        <div className="p-2 rounded-xl bg-rose-500/10 border border-rose-500/20">
                          <span className="text-[10px] text-rose-400 block">Пропусков</span>
                          <b className="text-white text-sm">{myAudit.summary.absent}</b>
                        </div>
                        <div className="p-2 rounded-xl bg-sky-500/10 border border-sky-500/20">
                          <span className="text-[10px] text-sky-400 block">Уважит.</span>
                          <b className="text-white text-sm">{myAudit.summary.excused}</b>
                        </div>
                      </div>
                    </div>

                    <div className="grid grid-cols-2 gap-2 pt-2 border-t border-white/5 text-xs">
                      <div className="p-2.5 rounded-xl bg-slate-900/60 flex items-center gap-2">
                        <Flame className="w-4 h-4 text-orange-400 shrink-0" />
                        <div>
                          <span className="text-[10px] text-slate-400 block">Серия без прогулов</span>
                          <b className="text-white">{myAudit.summary.streak} пар подряд</b>
                        </div>
                      </div>
                      <div className="p-2.5 rounded-xl bg-slate-900/60 flex items-center gap-2">
                        <Award className="w-4 h-4 text-emerald-400 shrink-0" />
                        <div className="min-w-0">
                          <span className="text-[10px] text-slate-400 block">Лучший предмет</span>
                          <b className="text-white truncate block">{myAudit.summary.best_subject || 'Пока нет данных'}</b>
                        </div>
                      </div>
                    </div>
                  </div>

                  {/* Статистика по предметам */}
                  {myAudit.by_subject?.length > 0 && (
                    <div className="glass-panel rounded-2xl p-4 border border-white/5 space-y-3">
                      <h4 className="text-xs font-bold uppercase tracking-wider text-slate-300">По предметам</h4>
                      {myAudit.by_subject.map(sub => (
                        <div key={sub.subject} className="space-y-1">
                          <div className="flex justify-between text-xs">
                            <span className="text-slate-200 font-medium truncate pr-2">{sub.subject}</span>
                            <span className="font-bold text-indigo-300 shrink-0">{sub.percent}%</span>
                          </div>
                          <div className="w-full h-1.5 bg-slate-800 rounded-full overflow-hidden">
                            <div className={`h-full rounded-full ${sub.percent >= 80 ? 'bg-emerald-500' : sub.percent >= 50 ? 'bg-amber-500' : 'bg-rose-500'}`} style={{ width: `${sub.percent}%` }} />
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </>
              )}
            </div>
          )
        )}

        {/* ================= 3. РАСПИСАНИЕ И ДЗ ================= */}
        {activeTab === 'schedule' && (
          <div className="space-y-4 animate-fadeIn">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 flex-1">
                <input type="date" value={selectedDate} onChange={(e) => setSelectedDate(e.target.value)} className="bg-slate-900/90 border border-slate-800 rounded-xl px-3 py-2 text-xs text-white flex-1" />
                <button onClick={() => setSelectedDate(new Date().toISOString().slice(0, 10))} className="px-2.5 py-2 bg-slate-800 text-slate-300 rounded-xl text-xs font-medium">Сегодня</button>
              </div>
              {isAdmin && (
                <div className="flex items-center gap-1.5">
                  <button onClick={handleKfuSync} disabled={kfuSyncing} className="px-2.5 py-2 rounded-xl bg-slate-800 text-indigo-300 border border-indigo-500/30 text-xs font-bold flex items-center gap-1">
                    <RefreshCw className={`w-3.5 h-3.5 ${kfuSyncing ? 'animate-spin' : ''}`} /> КФУ
                  </button>
                  <button
                    onClick={() => { setEditingSchedule(null); setScheduleForm({ subject_id: subjects[0]?.id || '', date: selectedDate, time_start: '08:30', time_end: '10:00', room: '', lesson_type: 'ПЗ', homework_text: '', notify: true }); setShowScheduleModal(true); }}
                    className="px-3 py-2 rounded-xl bg-indigo-600 text-white text-xs font-bold flex items-center gap-1"
                  >
                    <Plus className="w-4 h-4" /> Пара
                  </button>
                </div>
              )}
            </div>

            <div className="space-y-3">
              {scheduleItems?.length > 0 ? scheduleItems.map(item => (
                <div key={item.id} className="glass-panel rounded-2xl p-4 border border-white/5 space-y-3">
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center gap-2 mb-1">
                        <span className="text-xs font-bold px-2 py-0.5 rounded-lg bg-indigo-500/20 text-indigo-300 border border-indigo-500/30">{item.time_start} - {item.time_end}</span>
                        <span className="text-xs text-slate-400 truncate">Ауд. <b>{item.room || '—'}</b></span>
                      </div>
                      <div className="flex items-center gap-2">
                        <h3 className="text-base font-bold text-white">{item.subject_name}</h3>
                        <LessonTypeBadge type={item.lesson_type} />
                      </div>
                    </div>

                    {isAdmin && (
                      <div className="flex items-center gap-1 shrink-0">
                        <button
                          onClick={() => { setEditingSchedule(item); setScheduleForm({ subject_id: item.subject_id, date: item.date, time_start: item.time_start, time_end: item.time_end, room: item.room, lesson_type: item.lesson_type || '', homework_text: item.homework_text || '', notify: false }); setShowScheduleModal(true); }}
                          className="p-1.5 rounded-lg text-slate-400 hover:text-indigo-400"
                        >
                          <Edit2 className="w-3.5 h-3.5" />
                        </button>
                        <button
                          onClick={async () => { if (window.confirm('Удалить пару?')) { await api.deleteSchedule(item.id); loadSchedule(selectedDate); } }}
                          className="p-1.5 rounded-lg text-slate-400 hover:text-rose-400"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    )}
                  </div>

                  <div className="p-3 rounded-xl bg-slate-900/60 border border-slate-800/80 text-xs">
                    <span className="font-semibold text-amber-400 block mb-1">📝 Домашнее задание:</span>
                    <p className="text-slate-300">{item.homework_text || 'Задание не назначено'}</p>
                  </div>

                  {!isGuest && (
                    <div className="flex items-center justify-between pt-2 border-t border-white/5">
                      <span className="text-[11px] text-slate-400">Мой статус:</span>
                      <div className="flex items-center gap-1.5">
                        {['present', 'late', 'absent'].map(sk => {
                          const c = ATTENDANCE_CONFIG[sk];
                          return (
                            <button key={sk} onClick={() => handleQuickAttendance(item.id, sk)} className={`px-2 py-1 rounded-lg text-[10px] font-semibold border ${item.my_status === sk ? c.color : 'bg-slate-900/60 border-slate-800 text-slate-400'}`}>
                              {c.label}
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  )}
                </div>
              )) : (
                <div className="text-center py-12 text-slate-400 glass-panel rounded-2xl p-6 text-sm">На {selectedDate} пар не запланировано</div>
              )}
            </div>
          </div>
        )}

        {/* ================= 4. БАЗА ЗНАНИЙ (С МУЛЬТИЗАГРУЗКОЙ) ================= */}
        {activeTab === 'knowledge' && (
          <div className="space-y-4 animate-fadeIn">
            <div className="flex items-center gap-2">
              <div className="relative flex-1">
                <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
                <input type="text" placeholder="Поиск файлов..." value={searchQuery} onChange={(e) => setSearchQuery(e.target.value)} className="w-full bg-slate-900/90 border border-slate-800 rounded-xl pl-9 pr-3 py-2 text-xs text-white" />
              </div>
              {isAdmin && (
                <button
                  onClick={() => { setMaterialForm({ title_prefix: '', category: 'Конспект', subject_id: subjects[0]?.id || '', schedule_id: '', notify: true, files: [] }); setShowMaterialModal(true); }}
                  className="px-3 py-2 rounded-xl bg-indigo-600 text-white text-xs font-bold flex items-center gap-1"
                >
                  <Upload className="w-4 h-4" /> Загрузить
                </button>
              )}
            </div>

            <div className="flex items-center gap-1.5 overflow-x-auto pb-1">
              {CATEGORIES.map(cat => (
                <button key={cat} onClick={() => setSelectedCategory(cat)} className={`px-3 py-1.5 rounded-xl text-xs font-semibold whitespace-nowrap border ${selectedCategory === cat ? 'bg-indigo-600 text-white border-indigo-500' : 'bg-slate-900/80 text-slate-400 border-slate-800'}`}>
                  {cat}
                </button>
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
                      <div className="flex items-center gap-2 mb-1">
                        <span className="px-2 py-0.5 rounded-md text-[10px] font-bold bg-indigo-500/20 text-indigo-300">{mat.category}</span>
                        <span className="text-[11px] text-slate-400">{mat.subject_name}</span>
                      </div>
                      <h4 className="text-sm font-bold text-white">{mat.title}</h4>
                    </div>
                    {isAdmin && (
                      <button onClick={async () => { if (window.confirm('Удалить файл?')) { await api.deleteMaterial(mat.id); loadMaterials(); } }} className="p-1.5 text-slate-400 hover:text-rose-400">
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>
                  <div className="flex items-center justify-between pt-2 border-t border-white/5 text-[11px] text-slate-400">
                    <span>Загрузил: {mat.uploaded_by}</span>
                    <a href={mat.file_url} target="_blank" rel="noreferrer" className="px-3 py-1 rounded-xl bg-indigo-600/30 text-indigo-300 border border-indigo-500/40 font-bold flex items-center gap-1">
                      <Download className="w-3.5 h-3.5" /> Открыть
                    </a>
                  </div>
                </div>
              )) : (
                <div className="text-center py-10 text-slate-400 glass-panel rounded-2xl p-6 text-sm">Материалы не найдены</div>
              )}
            </div>
          </div>
        )}
      </main>

      {/* Нижняя навигация */}
      <nav className="fixed bottom-0 left-0 right-0 z-40 bg-slate-950/85 backdrop-blur-xl border-t border-white/10 px-4 py-2">
        <div className="max-w-lg mx-auto grid grid-cols-4 gap-1">
          {[
            { id: 'home', label: 'Главная', icon: LayoutDashboard },
            { id: 'journal', label: canEditAttendance ? 'Журнал' : 'Кабинет', icon: canEditAttendance ? ClipboardList : BarChart3 },
            { id: 'schedule', label: 'Расписание', icon: Calendar },
            { id: 'knowledge', label: 'База знаний', icon: FolderGit2 }
          ].map(tab => {
            const Icon = tab.icon;
            return (
              <button key={tab.id} onClick={() => setActiveTab(tab.id)} className={`flex flex-col items-center py-1.5 rounded-xl ${activeTab === tab.id ? 'text-indigo-400 font-bold' : 'text-slate-400'}`}>
                <Icon className="w-5 h-5 mb-0.5" />
                <span className="text-[10px]">{tab.label}</span>
              </button>
            );
          })}
        </div>
      </nav>

      {/* ================= МОДАЛКИ ================= */}

      {/* Вход старосты по паролю */}
      {showLoginModal && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-md flex items-center justify-center p-4">
          <div className="glass-dropdown w-full max-w-sm rounded-2xl p-5 border border-indigo-500/30 space-y-4">
            <div className="flex justify-between items-center border-b border-white/10 pb-3">
              <h3 className="text-base font-bold text-white flex items-center gap-2"><ShieldCheck className="w-5 h-5 text-indigo-400" /> Вход для старосты</h3>
              <button onClick={() => setShowLoginModal(false)}><X className="w-5 h-5 text-slate-400" /></button>
            </div>
            <form onSubmit={handleAdminLogin} className="space-y-3 text-xs">
              <input type="password" placeholder="Пароль старосты..." value={adminPasswordInput} onChange={(e) => setAdminPasswordInput(e.target.value)} required autoFocus className="w-full bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-white" />
              <div className="flex justify-end gap-2">
                <button type="button" onClick={() => setShowLoginModal(false)} className="px-4 py-2 rounded-xl bg-slate-800 text-slate-300">Отмена</button>
                <button type="submit" disabled={loginLoading} className="px-4 py-2 rounded-xl bg-indigo-600 text-white font-bold flex items-center gap-1"><Unlock className="w-3.5 h-3.5" /> Войти</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Первый вход: ФИО с проверкой и гостем */}
      {user && !user.profile_completed && (
        <div className="fixed inset-0 z-50 bg-black/85 backdrop-blur-md flex items-center justify-center p-4">
          <div className="glass-dropdown w-full max-w-sm rounded-2xl p-5 border border-indigo-500/40 space-y-4">
            <div className="flex items-center gap-2 border-b border-white/10 pb-3">
              <UserCheck className="w-5 h-5 text-indigo-400" />
              <h3 className="text-base font-bold text-white">Авторизация в группе</h3>
            </div>
            <p className="text-xs text-slate-300">Введите ваши <b>Фамилию, Имя и Отчество</b> для проверки по списку группы <b>{groupName}</b>.</p>
            <form onSubmit={handleSaveProfile} className="space-y-3 text-xs">
              <input type="text" placeholder="Например: Иванов Иван Иванович" value={fioInput} onChange={(e) => setFioInput(e.target.value)} required autoFocus className="w-full bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-white" />
              {authNotFoundMsg && (
                <div className="p-3 rounded-xl bg-rose-500/15 border border-rose-500/30 text-rose-200 space-y-2">
                  <p>{authNotFoundMsg}</p>
                  <button type="button" onClick={handleEnterGuest} className="w-full py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-white font-bold">
                    👁 Войти в режиме гостя
                  </button>
                </div>
              )}
              <button type="submit" disabled={fioSaving} className="w-full py-2.5 rounded-xl bg-indigo-600 text-white font-bold">
                {fioSaving ? 'Проверка...' : 'Войти'}
              </button>
            </form>
          </div>
        </div>
      )}

      {/* Редактировать своё имя в ЛК */}
      {showEditMyNameModal && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-md flex items-center justify-center p-4">
          <div className="glass-dropdown w-full max-w-sm rounded-2xl p-5 border border-indigo-500/30 space-y-4">
            <div className="flex justify-between items-center border-b border-white/10 pb-3">
              <h3 className="text-base font-bold text-white">Изменить имя</h3>
              <button onClick={() => setShowEditMyNameModal(false)}><X className="w-5 h-5 text-slate-400" /></button>
            </div>
            <form onSubmit={handleUpdateMyName} className="space-y-3 text-xs">
              <input type="text" value={myNewName} onChange={(e) => setMyNewName(e.target.value)} required className="w-full bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-white" />
              <button type="submit" className="w-full py-2.5 rounded-xl bg-indigo-600 text-white font-bold">Сохранить</button>
            </form>
          </div>
        </div>
      )}

      {/* @usernames список (только староста) */}
      {showUsernamesModal && isAdmin && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-md flex items-center justify-center p-4">
          <div className="glass-dropdown w-full max-w-md rounded-2xl p-5 border border-white/15 space-y-3 max-h-[85vh] flex flex-col">
            <div className="flex justify-between items-center border-b border-white/10 pb-2">
              <h3 className="text-sm font-bold text-white flex items-center gap-2"><Users className="w-4 h-4 text-indigo-400" /> Список группы и @usernames ({activeRoster.length})</h3>
              <button onClick={() => setShowUsernamesModal(false)}><X className="w-5 h-5 text-slate-400" /></button>
            </div>
            <div className="overflow-y-auto space-y-2 text-xs">
              {activeRoster.map((u, idx) => (
                <div key={u.id} className="flex items-center justify-between p-2.5 rounded-xl bg-slate-900/70 border border-slate-800">
                  <div>
                    <p className="font-bold text-white">{idx + 1}. {u.full_name}</p>
                    <span className="text-indigo-400">{u.username ? `@${u.username}` : 'Не привязан к ТГ'}</span>
                  </div>
                  <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${u.is_active ? 'bg-emerald-500/20 text-emerald-300' : 'bg-slate-800 text-slate-400'}`}>
                    {u.is_active ? 'Активен' : 'Неактивен'}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Меню ⋮ студента (редактирование, зам, ЧС, удаление) */}
      {managingStudent && isAdmin && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-md flex items-center justify-center p-4">
          <div className="glass-dropdown w-full max-w-sm rounded-2xl p-5 border border-indigo-500/30 space-y-4 text-xs">
            <div className="flex justify-between items-center border-b border-white/10 pb-2">
              <h3 className="text-sm font-bold text-white">Управление: {managingStudent.full_name}</h3>
              <button onClick={() => setManagingStudent(null)}><X className="w-5 h-5 text-slate-400" /></button>
            </div>

            <div className="space-y-2">
              <label className="text-slate-300 font-semibold block">Редактировать ФИО</label>
              <div className="flex gap-2">
                <input type="text" value={editStudentFio} onChange={(e) => setEditStudentFio(e.target.value)} className="flex-1 bg-slate-900 border border-slate-700 rounded-xl p-2 text-white" />
                <button onClick={() => handleUpdateManagedStudent({ full_name: editStudentFio })} className="px-3 py-2 rounded-xl bg-indigo-600 text-white font-bold">ОК</button>
              </div>
            </div>

            <div className="space-y-2 pt-2 border-t border-white/10">
              <label className="text-slate-300 font-semibold block">Назначить замом старосты (ставить прогулы)</label>
              <div className="flex gap-2">
                <select value={deputyHours} onChange={(e) => setDeputyHours(Number(e.target.value))} className="flex-1 bg-slate-900 border border-slate-700 rounded-xl p-2 text-white">
                  <option value={24}>На 24 часа (1 день)</option>
                  <option value={72}>На 3 дня</option>
                  <option value={168}>На 7 дней</option>
                  <option value={720}>На 30 дней</option>
                </select>
                <button onClick={() => handleUpdateManagedStudent({ deputy_hours: deputyHours })} className="px-3 py-2 rounded-xl bg-amber-600 text-white font-bold">Выдать</button>
              </div>
              {managingStudent.effective_role === 'deputy' && (
                <button onClick={() => handleUpdateManagedStudent({ deputy_hours: 0 })} className="w-full py-1.5 rounded-lg bg-slate-800 text-amber-300">Снять права зама сейчас</button>
              )}
            </div>

            <div className="grid grid-cols-2 gap-2 pt-2 border-t border-white/10">
              <button onClick={() => handleUpdateManagedStudent({ is_blocked: true })} className="py-2 rounded-xl bg-rose-600/20 text-rose-300 border border-rose-500/30 font-bold">В чёрный список</button>
              <button onClick={handleDeleteManagedStudent} className="py-2 rounded-xl bg-rose-600 text-white font-bold">Удалить</button>
            </div>
          </div>
        </div>
      )}

      {/* Добавить 1 студента */}
      {showAddStudentModal && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-md flex items-center justify-center p-4">
          <div className="glass-dropdown w-full max-w-sm rounded-2xl p-5 border border-indigo-500/30 space-y-3 text-xs">
            <div className="flex justify-between items-center border-b border-white/10 pb-2">
              <h3 className="text-sm font-bold text-white">Добавить студента</h3>
              <button onClick={() => setShowAddStudentModal(false)}><X className="w-5 h-5 text-slate-400" /></button>
            </div>
            <form onSubmit={handleAddManualStudent} className="space-y-3">
              <input type="text" placeholder="Иванов Иван Иванович" value={newStudentFio} onChange={(e) => setNewStudentFio(e.target.value)} required autoFocus className="w-full bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-white" />
              <button type="submit" className="w-full py-2.5 rounded-xl bg-indigo-600 text-white font-bold">Добавить</button>
            </form>
          </div>
        </div>
      )}

      {/* Массовый импорт списка группы */}
      {showImportModal && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-md flex items-center justify-center p-4">
          <div className="glass-dropdown w-full max-w-md rounded-2xl p-5 border border-indigo-500/30 space-y-3 text-xs">
            <div className="flex justify-between items-center border-b border-white/10 pb-2">
              <h3 className="text-sm font-bold text-white">Импорт списка группы</h3>
              <button onClick={() => setShowImportModal(false)}><X className="w-5 h-5 text-slate-400" /></button>
            </div>
            <p className="text-slate-300">Вставьте ФИО одногруппников — <b>каждое с новой строки</b>:</p>
            <form onSubmit={handleBulkImport} className="space-y-3">
              <textarea rows={8} placeholder={"Иванов Иван Иванович\nПетрова Анна Сергеевна\nСидоров Олег Петрович"} value={importLines} onChange={(e) => setImportLines(e.target.value)} required className="w-full bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-white" />
              <button type="submit" className="w-full py-2.5 rounded-xl bg-emerald-600 text-white font-bold">Загрузить весь список</button>
            </form>
          </div>
        </div>
      )}

      {/* Добавление / редактирование пары */}
      {showScheduleModal && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="glass-dropdown w-full max-w-md rounded-2xl p-5 border border-white/15 space-y-3 text-xs">
            <div className="flex justify-between items-center border-b border-white/10 pb-2">
              <h3 className="text-sm font-bold text-white">{editingSchedule ? 'Редактировать пару' : 'Новая пара'}</h3>
              <button onClick={() => setShowScheduleModal(false)}><X className="w-5 h-5 text-slate-400" /></button>
            </div>
            <form onSubmit={handleSaveSchedule} className="space-y-3">
              <select value={scheduleForm.subject_id} onChange={(e) => setScheduleForm({ ...scheduleForm, subject_id: Number(e.target.value) })} required className="w-full bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-white">
                <option value="">Выберите предмет</option>
                {subjects.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}
              </select>
              <div className="grid grid-cols-3 gap-2">
                <input type="date" value={scheduleForm.date} onChange={(e) => setScheduleForm({ ...scheduleForm, date: e.target.value })} required className="bg-slate-900 border border-slate-700 rounded-xl p-2 text-white" />
                <input type="text" placeholder="Ауд." value={scheduleForm.room} onChange={(e) => setScheduleForm({ ...scheduleForm, room: e.target.value })} required className="bg-slate-900 border border-slate-700 rounded-xl p-2 text-white" />
                <select value={scheduleForm.lesson_type} onChange={(e) => setScheduleForm({ ...scheduleForm, lesson_type: e.target.value })} className="bg-slate-900 border border-slate-700 rounded-xl p-2 text-white">
                  <option value="ПЗ">ПЗ (зелёный)</option>
                  <option value="ЛК">ЛК (жёлтый)</option>
                  <option value="ЛР">ЛР (синий)</option>
                </select>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <input type="time" value={scheduleForm.time_start} onChange={(e) => setScheduleForm({ ...scheduleForm, time_start: e.target.value })} required className="bg-slate-900 border border-slate-700 rounded-xl p-2 text-white" />
                <input type="time" value={scheduleForm.time_end} onChange={(e) => setScheduleForm({ ...scheduleForm, time_end: e.target.value })} required className="bg-slate-900 border border-slate-700 rounded-xl p-2 text-white" />
              </div>
              <textarea rows={3} placeholder="Домашнее задание..." value={scheduleForm.homework_text} onChange={(e) => setScheduleForm({ ...scheduleForm, homework_text: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-white" />
              <label className="flex items-center gap-2"><input type="checkbox" checked={scheduleForm.notify} onChange={(e) => setScheduleForm({ ...scheduleForm, notify: e.target.checked })} /> Уведомить группу в Telegram</label>
              <button type="submit" className="w-full py-2.5 rounded-xl bg-indigo-600 text-white font-bold">Сохранить</button>
            </form>
          </div>
        </div>
      )}

      {/* Мультизагрузка файлов в Базу знаний */}
      {showMaterialModal && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="glass-dropdown w-full max-w-md rounded-2xl p-5 border border-white/15 space-y-3 text-xs">
            <div className="flex justify-between items-center border-b border-white/10 pb-2">
              <h3 className="text-sm font-bold text-white flex items-center gap-2"><FilePlus2 className="w-4 h-4 text-indigo-400" /> Загрузить файлы (можно несколько)</h3>
              <button onClick={() => setShowMaterialModal(false)}><X className="w-5 h-5 text-slate-400" /></button>
            </div>
            <form onSubmit={handleUploadMaterialsBatch} className="space-y-3">
              <input type="file" multiple required onChange={(e) => setMaterialForm({ ...materialForm, files: e.target.files })} className="w-full text-slate-300 file:mr-3 file:py-2 file:px-3 file:rounded-xl file:border-0 file:bg-indigo-600 file:text-white" />
              {materialForm.files?.length > 0 && (
                <div className="p-2 rounded-xl bg-slate-900/70 border border-slate-800 max-h-24 overflow-y-auto space-y-1">
                  <span className="text-indigo-400 font-bold block">Выбрано файлов: {materialForm.files.length}</span>
                  {Array.from(materialForm.files).map((f, i) => <div key={i} className="truncate text-slate-300">• {f.name}</div>)}
                </div>
              )}
              <input type="text" placeholder="Общий заголовок / префикс (необязательно)" value={materialForm.title_prefix} onChange={(e) => setMaterialForm({ ...materialForm, title_prefix: e.target.value })} className="w-full bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-white" />
              <div className="grid grid-cols-2 gap-2">
                <select value={materialForm.category} onChange={(e) => setMaterialForm({ ...materialForm, category: e.target.value })} className="bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-white">
                  {CATEGORIES.filter(c => c !== 'Все').map(cat => <option key={cat} value={cat}>{cat}</option>)}
                </select>
                <select value={materialForm.subject_id} onChange={(e) => setMaterialForm({ ...materialForm, subject_id: e.target.value })} required className="bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-white">
                  <option value="">Выберите предмет</option>
                  {subjects.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}
                </select>
              </div>
              <label className="flex items-center gap-2"><input type="checkbox" checked={materialForm.notify} onChange={(e) => setMaterialForm({ ...materialForm, notify: e.target.checked })} /> Уведомить группу в Telegram</label>
              <button type="submit" disabled={uploading} className="w-full py-2.5 rounded-xl bg-indigo-600 text-white font-bold">
                {uploading ? 'Загрузка...' : 'Загрузить все выбранные файлы'}
              </button>
            </form>
          </div>
        </div>
      )}

      {toast && (
        <div className="fixed top-16 left-1/2 -translate-x-1/2 z-50 px-4 py-2.5 rounded-2xl glass-dropdown shadow-2xl border border-white/20 text-xs font-semibold text-white flex items-center gap-2">
          <Sparkles className="w-4 h-4 text-indigo-400" />
          <span>{toast.message}</span>
        </div>
      )}
    </div>
  );
}