import React, { useState, useEffect, useMemo } from 'react';
import {
  LayoutDashboard,
  Calendar,
  ClipboardList,
  FolderGit2,
  Bell,
  BellOff,
  Plus,
  Edit2,
  Trash2,
  Download,
  Upload,
  CheckCircle2,
  Clock,
  XCircle,
  AlertTriangle,
  FileText,
  BookOpen,
  ChevronRight,
  UserCheck,
  Building,
  GraduationCap,
  Sparkles,
  ExternalLink,
  Search,
  Filter,
  Check,
  RefreshCw,
  X,
  Lock,
  Unlock,
  KeyRound,
  ShieldCheck
} from 'lucide-react';
import { api, initTelegram, getTelegramWebApp } from './api';

// Статусы посещаемости
const ATTENDANCE_CONFIG = {
  present: {
    label: 'На паре',
    short: 'П',
    color: 'text-emerald-400 bg-emerald-500/15 border-emerald-500/30',
    btnColor: 'bg-emerald-600 hover:bg-emerald-500 text-white',
    icon: CheckCircle2,
  },
  late: {
    label: 'Опоздание',
    short: 'О',
    color: 'text-amber-400 bg-amber-500/15 border-amber-500/30',
    btnColor: 'bg-amber-600 hover:bg-amber-500 text-white',
    icon: Clock,
  },
  absent: {
    label: 'Не пришёл',
    short: 'Н',
    color: 'text-rose-400 bg-rose-500/15 border-rose-500/30',
    btnColor: 'bg-rose-600 hover:bg-rose-500 text-white',
    icon: XCircle,
  },
  excused: {
    label: 'Уважительная',
    short: 'У',
    color: 'text-sky-400 bg-sky-500/15 border-sky-500/30',
    btnColor: 'bg-sky-600 hover:bg-sky-500 text-white',
    icon: AlertTriangle,
  },
  unknown: {
    label: 'Не отмечен',
    short: '—',
    color: 'text-slate-400 bg-slate-800/60 border-slate-700/50',
    btnColor: 'bg-slate-700 hover:bg-slate-600 text-slate-200',
    icon: Clock,
  }
};

const CATEGORIES = ["Все", "Конспект", "Методичка", "ДЗ", "Шпаргалка", "Другое"];

export default function App() {
  const [activeTab, setActiveTab] = useState('home'); // home | journal | schedule | knowledge
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [toast, setToast] = useState(null);

  // Пользователь и настройки
  const [user, setUser] = useState(null);
  const [isTelegram, setIsTelegram] = useState(false);
  const [groupName, setGroupName] = useState("С(ПГС)-б-о 261 АСиА");

  // Вход для старосты по паролю
  const [showLoginModal, setShowLoginModal] = useState(false);
  const [adminPasswordInput, setAdminPasswordInput] = useState('');
  const [loginLoading, setLoginLoading] = useState(false);
  // Ввод ФИО и добавление студентов вручную
  const [fioInput, setFioInput] = useState('');
  const [fioSaving, setFioSaving] = useState(false);
  const [showAddStudentModal, setShowAddStudentModal] = useState(false);
  const [newStudentFio, setNewStudentFio] = useState('');
  const [addingStudent, setAddingStudent] = useState(false);

  // Данные расписания и предметов
  const [selectedDate, setSelectedDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [scheduleItems, setScheduleItems] = useState([]);
  const [subjects, setSubjects] = useState([]);

  // КФУ sync
  const [kfuSyncing, setKfuSyncing] = useState(false);
  const [kfuSyncResult, setKfuSyncResult] = useState(null);

  // Журнал и прогулы
  const [journalView, setJournalView] = useState('table'); // table | stats
  const [journalData, setJournalData] = useState({ pairs: [] });
  const [absenceThreshold, setAbsenceThreshold] = useState(5);
  const [statsData, setStatsData] = useState({ stats: [] });

  // База знаний
  const [materials, setMaterials] = useState([]);
  const [selectedCategory, setSelectedCategory] = useState("Все");
  const [selectedSubjectFilter, setSelectedSubjectFilter] = useState("all");
  const [searchQuery, setSearchQuery] = useState("");

  // Модальные окна расписания и материалов
  const [showScheduleModal, setShowScheduleModal] = useState(false);
  const [editingSchedule, setEditingSchedule] = useState(null);
  const [scheduleForm, setScheduleForm] = useState({
    subject_id: '',
    date: new Date().toISOString().slice(0, 10),
    time_start: '08:30',
    time_end: '10:00',
    room: '',
    homework_text: '',
    notify: true
  });

  const [showMaterialModal, setShowMaterialModal] = useState(false);
  const [materialForm, setMaterialForm] = useState({
    title: '',
    category: 'Конспект',
    subject_id: '',
    schedule_id: '',
    notify: true,
    file: null
  });
  const [uploading, setUploading] = useState(false);

  const showToast = (message, type = 'info') => {
    setToast({ message, type });
    setTimeout(() => setToast(null), 3500);
  };

  const isAdmin = user?.role === 'admin';

  // Инициализация при монтировании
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
        api.getMe().catch(() => ({ user: { full_name: "Петров Алексей", role: "student", notify_enabled: true } })),
        api.getSubjects().catch(() => [])
      ]);

      if (cfg?.group_name) setGroupName(cfg.group_name);
      if (meData?.user) setUser(meData.user);
      setSubjects(subjData || []);

      const todayStr = new Date().toISOString().slice(0, 10);
      await Promise.all([
        loadSchedule(todayStr),
        loadJournal(todayStr)
      ]);
    } catch (err) {
      console.error(err);
      showToast('Ошибка загрузки данных', 'error');
    } finally {
      setLoading(false);
    }
  };

  const handleRefresh = async () => {
    setRefreshing(true);
    try {
      const meData = await api.getMe().catch(() => null);
      if (meData?.user) setUser(meData.user);

      if (activeTab === 'home' || activeTab === 'schedule') {
        await Promise.all([
          loadSchedule(selectedDate),
          loadJournal(selectedDate)
        ]);
      } else if (activeTab === 'journal') {
        if (journalView === 'table') await loadJournal(selectedDate);
        else await loadStats(absenceThreshold);
      } else if (activeTab === 'knowledge') {
        await loadMaterials();
      }
      showToast('Данные обновлены', 'success');
    } catch (err) {
      showToast('Не удалось обновить', 'error');
    } finally {
      setRefreshing(false);
    }
  };

  // Вход старосты по паролю
  const handleAdminLogin = async (e) => {
    e.preventDefault();
    if (!adminPasswordInput.trim()) return;
    try {
      setLoginLoading(true);
      const res = await api.adminLogin(adminPasswordInput.trim());
      setUser(prev => ({ ...prev, role: res.role || 'admin' }));
      setShowLoginModal(false);
      setAdminPasswordInput('');
      showToast('👑 Режим старосты успешно активирован!', 'success');
      await handleRefresh();
    } catch (err) {
      showToast(err.message || 'Неверный пароль', 'error');
    } finally {
      setLoginLoading(false);
    }
  };
const handleSaveProfile = async (e) => {
  e.preventDefault();
  if (!fioInput.trim() || fioInput.trim().length < 3) {
    showToast('Введите Фамилию и Имя', 'warning');
    return;
  }
  try {
    setFioSaving(true);
    const res = await api.setProfile(fioInput.trim());
    setUser(prev => ({ ...prev, full_name: res.full_name, profile_completed: true }));
    showToast('✅ ФИО сохранено!', 'success');
    await handleRefresh();
  } catch (err) {
    showToast(err.message || 'Ошибка сохранения ФИО', 'error');
  } finally {
    setFioSaving(false);
  }
};

const handleAddManualStudent = async (e) => {
  e.preventDefault();
  if (!newStudentFio.trim()) return;
  try {
    setAddingStudent(true);
    await api.addManualStudent(newStudentFio.trim());
    setNewStudentFio('');
    setShowAddStudentModal(false);
    showToast('✅ Студент добавлен в список группы', 'success');
    await loadJournal(selectedDate);
  } catch (err) {
    showToast(err.message || 'Ошибка добавления', 'error');
  } finally {
    setAddingStudent(false);
  }
};
  // Выход из режима старосты
  const handleAdminLogout = async () => {
    try {
      const res = await api.adminLogout();
      setUser(prev => ({ ...prev, role: res.role || 'student' }));
      showToast('🔒 Режим старосты деактивирован', 'info');
      await handleRefresh();
    } catch (err) {
      showToast('Ошибка деактивации', 'error');
    }
  };

  // Синхронизация расписания с cfuv.ru
  const handleKfuSync = async () => {
    if (kfuSyncing) return;
    setKfuSyncing(true);
    setKfuSyncResult(null);
    try {
      const res = await api.syncKfuSchedule();
      setKfuSyncResult(res);
      showToast(`✅ Загружено ${res.total} пар (+${res.added} новых)`, 'success');
      // Обновляем расписание на текущую дату
      await loadSchedule(selectedDate);
    } catch (err) {
      showToast(`❌ ${err.message || 'Ошибка синхронизации'}`, 'error');
    } finally {
      setKfuSyncing(false);
    }
  };

  // Загрузка расписания
  const loadSchedule = async (dateStr) => {
    try {
      const res = await api.getSchedule(dateStr);
      setScheduleItems(res.items || []);
    } catch (err) {
      console.error(err);
    }
  };

  // Загрузка журнала
  const loadJournal = async (dateStr, scheduleId = null) => {
    try {
      const res = await api.getJournal({ date: dateStr, schedule_id: scheduleId });
      setJournalData(res);
    } catch (err) {
      console.error(err);
      showToast('Ошибка загрузки журнала', 'error');
    }
  };

  // Загрузка статистики
  const loadStats = async (thresh = absenceThreshold) => {
    try {
      const res = await api.getAttendanceStats(thresh);
      setStatsData(res);
    } catch (err) {
      console.error(err);
      showToast('Ошибка статистики', 'error');
    }
  };

  // Загрузка материалов
  const loadMaterials = async () => {
    try {
      const res = await api.getMaterials();
      setMaterials(res || []);
    } catch (err) {
      console.error(err);
    }
  };

  // Эффект при смене вкладок
  useEffect(() => {
    if (activeTab === 'home') {
      loadSchedule(selectedDate);
      loadJournal(selectedDate);
    } else if (activeTab === 'schedule') {
      loadSchedule(selectedDate);
    } else if (activeTab === 'journal') {
      if (journalView === 'table') loadJournal(selectedDate);
      else loadStats(absenceThreshold);
    } else if (activeTab === 'knowledge') {
      loadMaterials();
    }
  }, [activeTab, selectedDate, journalView]);

  // Быстрая самоотметка студента
  const handleQuickAttendance = async (scheduleId, statusKey) => {
    try {
      await api.quickAttendance(scheduleId, statusKey);
      setScheduleItems(prev => prev.map(item => item.id === scheduleId ? { ...item, my_status: statusKey } : item));
      await loadJournal(selectedDate);
      showToast(`Отметка сохранена: ${ATTENDANCE_CONFIG[statusKey]?.label || statusKey}`, 'success');
    } catch (err) {
      showToast(err.message || 'Ошибка отметки', 'error');
    }
  };

  // Староста меняет отметку студента в журнале
  const handleJournalStatusChange = async (scheduleId, userId, newStatus) => {
    if (!isAdmin) {
      showToast('Только староста может менять отметки группы', 'warning');
      return;
    }
    try {
      await api.updateJournal([{ schedule_id: scheduleId, user_id: userId, status: newStatus }]);

      // Обновляем локальное состояние журнала
      if (journalData.pairs) {
        setJournalData(prev => ({
          ...prev,
          pairs: prev.pairs.map(p => {
            if (p.schedule_id === scheduleId) {
              return {
                ...p,
                students: p.students.map(s => s.user_id === userId ? { ...s, status: newStatus } : s)
              };
            }
            return p;
          })
        }));
      } else if (journalData.students) {
        setJournalData(prev => ({
          ...prev,
          students: prev.students.map(s => s.user_id === userId ? { ...s, status: newStatus } : s)
        }));
      }
      showToast('Отметка обновлена', 'success');
    } catch (err) {
      showToast('Ошибка сохранения отметки', 'error');
    }
  };

  // Скачивание Excel
  const handleExportExcel = async () => {
    try {
      showToast('Генерация отчета Excel...', 'info');
      await api.downloadExportExcel();
      showToast('Файл успешно сохранен', 'success');
    } catch (err) {
      showToast('Не удалось скачать файл', 'error');
    }
  };

  // Переключение уведомлений
  const handleToggleNotify = async () => {
    try {
      const res = await api.toggleNotify();
      setUser(prev => ({ ...prev, notify_enabled: res.notify_enabled }));
      showToast(res.notify_enabled ? '🔔 Уведомления включены' : '🔕 Уведомления выключены', 'info');
    } catch (err) {
      showToast('Ошибка переключения уведомлений', 'error');
    }
  };

  // Текущая или ближайшая пара на сегодня
  const currentPair = useMemo(() => {
    if (!scheduleItems || scheduleItems.length === 0) return null;
    return scheduleItems[0];
  }, [scheduleItems]);

  // Счётчики посещаемости текущей пары (На паре / Опаздывают / Не придут / Молчат)
  const currentPairCounters = useMemo(() => {
    if (!currentPair || !journalData?.pairs) {
      return { present: 0, late: 0, absent: 0, unknown: 0 };
    }
    const pair = journalData.pairs.find(p => p.schedule_id === currentPair.id);
    if (!pair || !pair.students) {
      return { present: 0, late: 0, absent: 0, unknown: 0 };
    }
    const counts = { present: 0, late: 0, absent: 0, unknown: 0 };
    pair.students.forEach(s => {
      if (s.status === 'present') counts.present++;
      else if (s.status === 'late') counts.late++;
      else if (s.status === 'absent') counts.absent++;
      else counts.unknown++;
    });
    return counts;
  }, [currentPair, journalData]);

  // Фильтрация материалов
  const filteredMaterials = useMemo(() => {
    return materials.filter(m => {
      const matchesCategory = selectedCategory === "Все" || m.category === selectedCategory;
      const matchesSubject = selectedSubjectFilter === "all" || String(m.subject_id) === String(selectedSubjectFilter);
      const matchesSearch = !searchQuery || m.title.toLowerCase().includes(searchQuery.toLowerCase()) || m.subject_name.toLowerCase().includes(searchQuery.toLowerCase());
      return matchesCategory && matchesSubject && matchesSearch;
    });
  }, [materials, selectedCategory, selectedSubjectFilter, searchQuery]);

  // Сохранение пары (добавление / редактирование)
  const handleSaveSchedule = async (e) => {
    e.preventDefault();
    if (!isAdmin) {
      showToast('Только староста может редактировать расписание', 'warning');
      return;
    }
    try {
      if (editingSchedule) {
        await api.updateSchedule(editingSchedule.id, scheduleForm);
        showToast('Пара успешно обновлена', 'success');
      } else {
        await api.createSchedule(scheduleForm);
        showToast('Пара добавлена в расписание', 'success');
      }
      setShowScheduleModal(false);
      setEditingSchedule(null);
      await loadSchedule(selectedDate);
    } catch (err) {
      showToast(err.message || 'Ошибка сохранения пары', 'error');
    }
  };

  const handleDeleteSchedule = async (id) => {
    if (!isAdmin) return;
    if (!window.confirm('Удалить эту пару из расписания?')) return;
    try {
      await api.deleteSchedule(id);
      showToast('Пара удалена', 'info');
      await loadSchedule(selectedDate);
    } catch (err) {
      showToast('Ошибка удаления', 'error');
    }
  };

  // Загрузка материала (только староста)
  const handleUploadMaterial = async (e) => {
    e.preventDefault();
    if (!isAdmin) {
      showToast('Только староста может загружать материалы', 'warning');
      return;
    }
    if (!materialForm.file) {
      showToast('Выберите файл для загрузки', 'warning');
      return;
    }
    try {
      setUploading(true);
      const fd = new FormData();
      fd.append('file', materialForm.file);
      fd.append('title', materialForm.title || materialForm.file.name);
      fd.append('category', materialForm.category);
      fd.append('subject_id', materialForm.subject_id);
      if (materialForm.schedule_id) fd.append('schedule_id', materialForm.schedule_id);
      fd.append('notify', materialForm.notify ? 'true' : 'false');

      await api.uploadMaterial(fd);
      showToast(materialForm.notify ? 'Файл загружен и разослан группе!' : 'Файл успешно загружен', 'success');
      setShowMaterialModal(false);
      setMaterialForm({
        title: '',
        category: 'Конспект',
        subject_id: '',
        schedule_id: '',
        notify: true,
        file: null
      });
      await loadMaterials();
    } catch (err) {
      showToast(err.message || 'Ошибка загрузки файла', 'error');
    } finally {
      setUploading(false);
    }
  };

  const handleDeleteMaterial = async (id) => {
    if (!isAdmin) return;
    if (!window.confirm('Удалить этот файл?')) return;
    try {
      await api.deleteMaterial(id);
      showToast('Файл удален', 'info');
      await loadMaterials();
    } catch (err) {
      showToast('Ошибка удаления', 'error');
    }
  };

  if (loading) {
    return (
      <div className="min-h-screen bg-[#080c15] flex flex-col items-center justify-center p-6 text-slate-300">
        <div className="w-12 h-12 border-4 border-indigo-500/20 border-t-indigo-500 rounded-full animate-spin mb-4"></div>
        <p className="text-sm font-medium tracking-wide">Загрузка группы {groupName}...</p>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-[#080c15] text-slate-100 flex flex-col pb-24 select-none">
      {/* Dev Mode Banner (если открыто в браузере вне Telegram) */}
      {!isTelegram && (
        <div className="bg-indigo-950/80 border-b border-indigo-800/50 px-4 py-2 text-xs flex items-center justify-between text-indigo-300">
          <div className="flex items-center gap-1.5">
            <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse"></span>
            <span>Режим ПК: <b>{user?.full_name}</b> ({isAdmin ? '👑 Староста' : '🎓 Студент'})</span>
          </div>
          <span className="bg-indigo-900/90 text-indigo-200 px-2 py-0.5 rounded text-[10px]">Dev Mode</span>
        </div>
      )}

      {/* Верхняя панель (Header) */}
      <header className="sticky top-0 z-30 px-4 py-3.5 glass-panel border-b border-white/5 backdrop-blur-xl">
        <div className="flex items-center justify-between">
          <div>
            <div className="flex items-center gap-2">
              <span className="text-[11px] font-semibold tracking-wider text-indigo-400 uppercase flex items-center gap-1">
                <Building className="w-3.5 h-3.5 text-indigo-400" />
                АСиА • Кафедра ПГС
              </span>
            </div>
            <h1 className="text-base font-bold text-white tracking-tight">{groupName}</h1>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={handleToggleNotify}
              className={`p-2 rounded-xl border transition-all ${
                user?.notify_enabled
                  ? 'bg-indigo-600/20 text-indigo-300 border-indigo-500/30'
                  : 'bg-slate-800/40 text-slate-400 border-slate-700/50'
              }`}
              title="Уведомления бота"
            >
              {user?.notify_enabled ? <Bell className="w-4 h-4 text-indigo-400" /> : <BellOff className="w-4 h-4" />}
            </button>

            <button
              onClick={handleRefresh}
              disabled={refreshing}
              className={`p-2 rounded-xl bg-slate-800/40 border border-slate-700/50 text-slate-300 ${refreshing ? 'animate-spin' : ''}`}
              title="Обновить"
            >
              <RefreshCw className="w-4 h-4" />
            </button>

            {/* Бейдж роли и кнопка входа/выхода старосты */}
            {isAdmin ? (
              <div className="flex items-center gap-1.5">
                <span className="px-2.5 py-1 rounded-xl text-xs font-semibold flex items-center gap-1 border bg-amber-500/15 text-amber-300 border-amber-500/30">
                  <GraduationCap className="w-3.5 h-3.5" />
                  <span>Староста</span>
                </span>
                <button
                  onClick={handleAdminLogout}
                  title="Заблокировать / Выйти из режима старосты"
                  className="px-2 py-1 rounded-xl bg-rose-500/15 hover:bg-rose-500/25 text-rose-300 border border-rose-500/30 text-xs font-medium flex items-center gap-1 transition-all"
                >
                  <Lock className="w-3.5 h-3.5" />
                  <span className="hidden sm:inline">Выйти</span>
                </button>
              </div>
            ) : (
              <div className="flex items-center gap-1.5">
                <span className="px-2.5 py-1 rounded-xl text-xs font-semibold flex items-center gap-1 border bg-slate-800/70 text-slate-300 border-slate-700/50">
                  <GraduationCap className="w-3.5 h-3.5" />
                  <span>Студент</span>
                </span>
                <button
                  onClick={() => { setAdminPasswordInput(''); setShowLoginModal(true); }}
                  title="Вход для старосты по паролю"
                  className="px-2.5 py-1 rounded-xl bg-indigo-600/20 hover:bg-indigo-600/35 text-indigo-300 border border-indigo-500/40 text-xs font-semibold flex items-center gap-1 transition-all shadow-sm"
                >
                  <KeyRound className="w-3.5 h-3.5" />
                  <span>Вход</span>
                </button>
              </div>
            )}
          </div>
        </div>
      </header>

      {/* Основной контент экранов */}
      <main className="flex-1 px-4 pt-4 space-y-5 max-w-lg mx-auto w-full">
        {/* ================= Вкладка 1: ГЛАВНАЯ ================= */}
        {activeTab === 'home' && (
          <div className="space-y-5 animate-fadeIn">
            {/* Карточка текущей/ближайшей пары */}
            <div className="glass-panel rounded-2xl p-4 border border-indigo-500/20 relative overflow-hidden">
              <div className="absolute -top-12 -right-12 w-32 h-32 bg-indigo-600/10 rounded-full blur-2xl pointer-events-none"></div>

              <div className="flex items-center justify-between mb-3">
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
                  <h3 className="text-lg font-bold text-white mb-1">{currentPair.subject_name}</h3>
                  <p className="text-xs text-slate-400 mb-3 flex items-center gap-2">
                    <span>🚪 Ауд. <b>{currentPair.room || 'Не указана'}</b></span>
                    <span>•</span>
                    <span>📅 {currentPair.date}</span>
                  </p>

                  {/* Счётчики группы: На паре / Опаздывают / Не придут / Молчат */}
                  <div className="grid grid-cols-4 gap-1.5 mb-3.5">
                    <div className="p-2 rounded-xl bg-emerald-500/10 border border-emerald-500/20 text-center">
                      <span className="text-[10px] text-emerald-400 block font-medium">На паре</span>
                      <span className="text-sm font-bold text-emerald-300">{currentPairCounters.present}</span>
                    </div>
                    <div className="p-2 rounded-xl bg-amber-500/10 border border-amber-500/20 text-center">
                      <span className="text-[10px] text-amber-400 block font-medium">Опаздывают</span>
                      <span className="text-sm font-bold text-amber-300">{currentPairCounters.late}</span>
                    </div>
                    <div className="p-2 rounded-xl bg-rose-500/10 border border-rose-500/20 text-center">
                      <span className="text-[10px] text-rose-400 block font-medium">Не придут</span>
                      <span className="text-sm font-bold text-rose-300">{currentPairCounters.absent}</span>
                    </div>
                    <div className="p-2 rounded-xl bg-slate-800/50 border border-slate-700/40 text-center">
                      <span className="text-[10px] text-slate-400 block font-medium">Молчат</span>
                      <span className="text-sm font-bold text-slate-300">{currentPairCounters.unknown}</span>
                    </div>
                  </div>

                  {/* Домашнее задание */}
                  {currentPair.homework_text && (
                    <div className="p-2.5 rounded-xl bg-slate-900/60 border border-slate-800 text-xs text-slate-300 mb-4">
                      <span className="text-amber-400 font-semibold block mb-0.5">📝 Задание:</span>
                      {currentPair.homework_text}
                    </div>
                  )}

                  {/* Быстрая самоотметка студента */}
                  <div className="border-t border-white/5 pt-3">
                    <span className="text-[11px] font-medium text-slate-400 block mb-2">
                      Твоя отметка перед парой:
                    </span>
                    <div className="grid grid-cols-4 gap-2">
                      {[
                        { key: 'present', label: 'На паре', icon: CheckCircle2, color: 'emerald' },
                        { key: 'late', label: 'Опаздываю', icon: Clock, color: 'amber' },
                        { key: 'absent', label: 'Не приду', icon: XCircle, color: 'rose' },
                        { key: 'excused', label: 'Уваж.', icon: AlertTriangle, color: 'sky' }
                      ].map(item => {
                        const isCurrent = currentPair.my_status === item.key;
                        const IconComponent = item.icon;
                        return (
                          <button
                            key={item.key}
                            onClick={() => handleQuickAttendance(currentPair.id, item.key)}
                            className={`p-2 rounded-xl text-center flex flex-col items-center justify-center gap-1 border transition-all ${
                              isCurrent
                                ? `bg-${item.color}-500/25 border-${item.color}-500 text-white shadow-lg`
                                : 'bg-slate-900/50 border-slate-800 text-slate-400 hover:text-slate-200'
                            }`}
                          >
                            <IconComponent className="w-4 h-4" />
                            <span className="text-[10px] font-semibold">{item.label}</span>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                </div>
              ) : (
                <div className="text-center py-6 text-slate-400">
                  <BookOpen className="w-8 h-8 mx-auto mb-2 text-slate-600" />
                  <p className="text-sm">Занятий на сегодня не запланировано</p>
                  <button
                    onClick={() => setActiveTab('schedule')}
                    className="mt-3 text-xs text-indigo-400 font-medium hover:underline"
                  >
                    Открыть расписание на другие дни →
                  </button>
                </div>
              )}
            </div>

            {/* Сетка «Быстрые действия» */}
            <div>
              <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-3 px-1">
                Быстрые действия
              </h2>
              <div className="grid grid-cols-2 gap-3">
                <button
                  onClick={() => { setActiveTab('journal'); setJournalView('table'); }}
                  className="glass-panel-interactive rounded-2xl p-3.5 text-left flex items-start gap-3"
                >
                  <div className="p-2.5 rounded-xl bg-indigo-500/20 text-indigo-400 border border-indigo-500/30">
                    <ClipboardList className="w-5 h-5" />
                  </div>
                  <div>
                    <h4 className="text-sm font-bold text-white">Студенты</h4>
                    <p className="text-[11px] text-slate-400 mt-0.5">Журнал группы</p>
                  </div>
                </button>

                <button
                  onClick={() => setActiveTab('schedule')}
                  className="glass-panel-interactive rounded-2xl p-3.5 text-left flex items-start gap-3"
                >
                  <div className="p-2.5 rounded-xl bg-amber-500/20 text-amber-400 border border-amber-500/30">
                    <Calendar className="w-5 h-5" />
                  </div>
                  <div>
                    <h4 className="text-sm font-bold text-white">Расписание</h4>
                    <p className="text-[11px] text-slate-400 mt-0.5">Пары и задания</p>
                  </div>
                </button>

                <button
                  onClick={handleExportExcel}
                  className="glass-panel-interactive rounded-2xl p-3.5 text-left flex items-start gap-3"
                >
                  <div className="p-2.5 rounded-xl bg-emerald-500/20 text-emerald-400 border border-emerald-500/30">
                    <Download className="w-5 h-5" />
                  </div>
                  <div>
                    <h4 className="text-sm font-bold text-white">Отчёты .xlsx</h4>
                    <p className="text-[11px] text-slate-400 mt-0.5">Выгрузка в Excel</p>
                  </div>
                </button>

                <button
                  onClick={() => { setActiveTab('journal'); setJournalView('stats'); }}
                  className="glass-panel-interactive rounded-2xl p-3.5 text-left flex items-start gap-3"
                >
                  <div className="p-2.5 rounded-xl bg-rose-500/20 text-rose-400 border border-rose-500/30">
                    <AlertTriangle className="w-5 h-5" />
                  </div>
                  <div>
                    <h4 className="text-sm font-bold text-white">Прогулы</h4>
                    <p className="text-[11px] text-slate-400 mt-0.5">Зона риска и долги</p>
                  </div>
                </button>
              </div>
            </div>

            {/* Профиль студента */}
            <div className="glass-panel rounded-2xl p-4 border border-white/5 flex items-center justify-between">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-indigo-600/30 border border-indigo-500/40 flex items-center justify-center text-indigo-300 font-bold">
                  261
                </div>
                <div>
                  <h4 className="text-xs font-bold text-white uppercase tracking-wider">Профиль</h4>
                  <p className="text-xs text-slate-300 font-semibold">{user?.full_name}</p>
                </div>
              </div>
              <div className="text-right">
                <span className="text-[10px] text-slate-400 block">Статус:</span>
                <span className={`text-xs font-semibold ${isAdmin ? 'text-amber-300' : 'text-slate-300'}`}>
                  {isAdmin ? '👑 Староста' : '🎓 Студент'}
                </span>
              </div>
            </div>
          </div>
        )}

        {/* ================= Вкладка 2: ЖУРНАЛ И ПРОГУЛЫ ================= */}
        {activeTab === 'journal' && (
          <div className="space-y-4 animate-fadeIn">
            {/* Переключатель Таблица / Прогулы */}
            <div className="p-1 rounded-2xl bg-slate-900/80 border border-slate-800 flex items-center">
              <button
                onClick={() => setJournalView('table')}
                className={`flex-1 py-2 text-xs font-bold rounded-xl transition-all flex items-center justify-center gap-1.5 ${
                  journalView === 'table'
                    ? 'bg-indigo-600 text-white shadow-md'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                <ClipboardList className="w-4 h-4" />
                Журнал за день
              </button>
              <button
                onClick={() => setJournalView('stats')}
                className={`flex-1 py-2 text-xs font-bold rounded-xl transition-all flex items-center justify-center gap-1.5 ${
                  journalView === 'stats'
                    ? 'bg-indigo-600 text-white shadow-md'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                <AlertTriangle className="w-4 h-4" />
                Прогулы и Риск
              </button>
            </div>

            {/* Вид 1: Журнал посещаемости */}
            {journalView === 'table' && (
              <div className="space-y-4">
                {/* Выбор даты */}
                <div className="flex items-center gap-2">
                  <input
                    type="date"
                    value={selectedDate}
                    onChange={(e) => setSelectedDate(e.target.value)}
                    className="flex-1 bg-slate-900/90 border border-slate-800 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-indigo-500"
                  />
                  <button
                    onClick={() => setSelectedDate(new Date().toISOString().slice(0, 10))}
                    className="px-3 py-2 bg-slate-800/80 hover:bg-slate-700/80 text-slate-300 rounded-xl text-xs font-medium border border-slate-700/60"
                  >
                    Сегодня
                  </button>
                  {isAdmin && (
                    <button
                      onClick={() => setShowAddStudentModal(true)}
                      className="px-3 py-2 bg-indigo-600 hover:bg-indigo-500 text-white rounded-xl text-xs font-bold flex items-center gap-1"
                    >
                      <Plus className="w-4 h-4" />
                      Студент
                    </button>
                  )}
                </div>

                {/* Подсказка для студента */}
                {!isAdmin && (
                  <div className="px-3 py-2 rounded-xl bg-slate-900/50 border border-slate-800 text-[11px] text-slate-400 flex items-center gap-2">
                    <Lock className="w-3.5 h-3.5 text-indigo-400 flex-shrink-0" />
                    <span>Просмотр журнала. Редактировать отметки группы может только староста.</span>
                  </div>
                )}

                {/* Пары за выбранный день */}
                {journalData.pairs && journalData.pairs.length > 0 ? (
                  journalData.pairs.map(pair => (
                    <div key={pair.schedule_id} className="glass-panel rounded-2xl p-4 border border-white/5 space-y-3">
                      <div className="flex items-center justify-between border-b border-white/5 pb-2">
                        <div>
                          <span className="text-[11px] font-bold text-indigo-400">{pair.time_start} - {pair.time_end}</span>
                          <h4 className="text-sm font-bold text-white">{pair.subject_name}</h4>
                        </div>
                        <span className="text-xs text-slate-400">Ауд. {pair.room || '—'}</span>
                      </div>

                      {/* Список студентов пары */}
                      <div className="space-y-2">
                        {pair.students.map(st => {
                          const conf = ATTENDANCE_CONFIG[st.status] || ATTENDANCE_CONFIG.unknown;
                          return (
                            <div
                              key={st.user_id}
                              className="flex items-center justify-between p-2 rounded-xl bg-slate-900/40 border border-slate-800/60"
                            >
                              <span className="text-xs font-medium text-slate-200">{st.full_name}</span>

                              {/* Староста кликом меняет статус любого студента */}
                              {isAdmin ? (
                                <div className="flex items-center gap-1">
                                  {['present', 'late', 'absent', 'excused'].map(sk => {
                                    const isSel = st.status === sk;
                                    const c = ATTENDANCE_CONFIG[sk];
                                    return (
                                      <button
                                        key={sk}
                                        onClick={() => handleJournalStatusChange(pair.schedule_id, st.user_id, sk)}
                                        className={`w-7 h-7 rounded-lg text-xs font-bold transition-all flex items-center justify-center ${
                                          isSel
                                            ? c.btnColor + ' shadow-md scale-105'
                                            : 'bg-slate-800/80 text-slate-400 hover:text-white'
                                        }`}
                                        title={c.label}
                                      >
                                        {c.short}
                                      </button>
                                    );
                                  })}
                                </div>
                              ) : (
                                <span className={`px-2 py-0.5 rounded-lg text-[11px] font-semibold border ${conf.color}`}>
                                  {conf.label}
                                </span>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  ))
                ) : (
                  <div className="text-center py-10 text-slate-400 glass-panel rounded-2xl p-6">
                    <ClipboardList className="w-8 h-8 mx-auto mb-2 text-slate-600" />
                    <p className="text-sm">Нет данных о парах на этот день</p>
                  </div>
                )}
              </div>
            )}

            {/* Вид 2: Прогулы и риск */}
            {journalView === 'stats' && (
              <div className="space-y-4">
                {/* Панель настройки порога и кнопки экспорта */}
                <div className="glass-panel rounded-2xl p-4 border border-white/5 space-y-3">
                  <div className="flex items-center justify-between">
                    <div>
                      <h3 className="text-sm font-bold text-white">Порог пропусков</h3>
                      <p className="text-xs text-slate-400">Тревожный порог для деканата: <b>{absenceThreshold}</b> пар</p>
                    </div>
                    <button
                      onClick={handleExportExcel}
                      className="px-3 py-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-bold flex items-center gap-1.5 shadow-lg shadow-emerald-900/30"
                    >
                      <Download className="w-3.5 h-3.5" />
                      Excel .xlsx
                    </button>
                  </div>

                  <input
                    type="range"
                    min="1"
                    max="20"
                    value={absenceThreshold}
                    onChange={(e) => {
                      const v = Number(e.target.value);
                      setAbsenceThreshold(v);
                      loadStats(v);
                    }}
                    className="w-full accent-indigo-500 cursor-pointer"
                  />
                </div>

                {/* Список студентов со статистикой и прогресс-барами */}
                <div className="space-y-2.5">
                  {statsData.stats && statsData.stats.map(st => {
                    const isExceed = st.is_risk;
                    const pct = st.attendance_percent || 0;
                    return (
                      <div
                        key={st.user_id}
                        className={`glass-panel rounded-2xl p-3.5 border transition-all ${
                          isExceed ? 'border-rose-500/40 bg-rose-950/10' : 'border-white/5'
                        }`}
                      >
                        <div className="flex items-center justify-between mb-2">
                          <div className="flex items-center gap-2">
                            <span className="text-xs font-bold text-white">{st.full_name}</span>
                            {isExceed && (
                              <span className="px-2 py-0.5 rounded-md bg-rose-500/20 text-rose-400 border border-rose-500/30 text-[10px] font-bold animate-pulse">
                                На грани
                              </span>
                            )}
                          </div>
                          <span className={`text-xs font-bold ${pct >= 80 ? 'text-emerald-400' : pct >= 60 ? 'text-amber-400' : 'text-rose-400'}`}>
                            {pct}%
                          </span>
                        </div>

                        {/* Прогресс-бар посещаемости */}
                        <div className="w-full h-1.5 bg-slate-800 rounded-full overflow-hidden mb-2">
                          <div
                            className={`h-full rounded-full transition-all duration-500 ${
                              pct >= 80 ? 'bg-emerald-500' : pct >= 60 ? 'bg-amber-500' : 'bg-rose-500'
                            }`}
                            style={{ width: `${pct}%` }}
                          />
                        </div>

                        {/* Детализация пропусков */}
                        <div className="flex items-center justify-between text-[11px] text-slate-400 pt-1 border-t border-white/5">
                          <span>На парах: <b className="text-emerald-400">{st.present_count}</b></span>
                          <span>Опозданий: <b className="text-amber-400">{st.late_count}</b></span>
                          <span>Пропусков: <b className="text-rose-400">{st.absent_count}</b></span>
                          <span>Уважит.: <b className="text-sky-400">{st.excused_count}</b></span>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}
          </div>
        )}

        {/* ================= Вкладка 3: РАСПИСАНИЕ И ДЗ ================= */}
        {activeTab === 'schedule' && (
          <div className="space-y-4 animate-fadeIn">
            {/* Навигация по датам и кнопка добавления для старосты */}
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 flex-1">
                <input
                  type="date"
                  value={selectedDate}
                  onChange={(e) => setSelectedDate(e.target.value)}
                  className="bg-slate-900/90 border border-slate-800 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-indigo-500 flex-1"
                />{isAdmin && (
                  <button
                    onClick={handleKfuSync}
                    disabled={kfuSyncing}
                    className="px-2.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-indigo-300 border border-indigo-500/30 text-xs font-bold flex items-center gap-1"
                    title="Загрузить расписание с cfuv.ru"
                  >
                    <RefreshCw className={`w-3.5 h-3.5 ${kfuSyncing ? 'animate-spin' : ''}`} />
                    КФУ
                  </button>
                )}
                <button
                  onClick={() => setSelectedDate(new Date().toISOString().slice(0, 10))}
                  className="px-2.5 py-2 bg-slate-800 text-slate-300 rounded-xl text-xs font-medium border border-slate-700/60"
                >
                  Сегодня
                </button>
              </div>

              {/* Кнопка добавления пары (только в режиме Староста) */}
              {isAdmin && (
                <button
                  onClick={() => {
                    setEditingSchedule(null);
                    setScheduleForm({
                      subject_id: subjects[0]?.id || '',
                      date: selectedDate,
                      time_start: '08:30',
                      time_end: '10:00',
                      room: '',
                      homework_text: '',
                      notify: true
                    });
                    setShowScheduleModal(true);
                  }}
                  className="px-3 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-bold flex items-center gap-1 shadow-lg shadow-indigo-900/30"
                >
                  <Plus className="w-4 h-4" />
                  Пара
                </button>
              )}
            </div>

            {/* Список пар на выбранный день */}
            <div className="space-y-3">
              {scheduleItems && scheduleItems.length > 0 ? (
                scheduleItems.map(item => (
                  <div key={item.id} className="glass-panel rounded-2xl p-4 border border-white/5 space-y-3">
                    <div className="flex items-start justify-between">
                      <div>
                        <div className="flex items-center gap-2 mb-1">
                          <span className="text-xs font-bold px-2 py-0.5 rounded-lg bg-indigo-500/20 text-indigo-300 border border-indigo-500/30">
                            {item.time_start} - {item.time_end}
                          </span>
                          <span className="text-xs text-slate-400 font-medium">Ауд. <b>{item.room || 'Не указана'}</b></span>
                        </div>
                        <h3 className="text-base font-bold text-white">{item.subject_name}</h3>
                      </div>

                      {/* Редактирование пары (только Староста) */}
                      {isAdmin && (
                        <div className="flex items-center gap-1">
                          <button
                            onClick={() => {
                              setEditingSchedule(item);
                              setScheduleForm({
                                subject_id: item.subject_id,
                                date: item.date,
                                time_start: item.time_start,
                                time_end: item.time_end,
                                room: item.room,
                                homework_text: item.homework_text || '',
                                notify: false
                              });
                              setShowScheduleModal(true);
                            }}
                            className="p-1.5 rounded-lg text-slate-400 hover:text-indigo-400 hover:bg-slate-800"
                            title="Редактировать пару"
                          >
                            <Edit2 className="w-3.5 h-3.5" />
                          </button>
                          <button
                            onClick={() => handleDeleteSchedule(item.id)}
                            className="p-1.5 rounded-lg text-slate-400 hover:text-rose-400 hover:bg-slate-800"
                            title="Удалить пару"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      )}
                    </div>

                    {/* Домашнее задание */}
                    <div className="p-3 rounded-xl bg-slate-900/60 border border-slate-800/80 text-xs">
                      <div className="flex items-center justify-between mb-1">
                        <span className="font-semibold text-amber-400 flex items-center gap-1">
                          📝 Домашнее задание:
                        </span>
                        {item.materials_count > 0 && (
                          <span className="text-[10px] text-indigo-400 bg-indigo-500/10 px-2 py-0.5 rounded-md border border-indigo-500/20">
                            📎 Файлов: {item.materials_count}
                          </span>
                        )}
                      </div>
                      <p className="text-slate-300 leading-relaxed">
                        {item.homework_text || 'Задание не назначено'}
                      </p>
                    </div>

                    {/* Самоотметка студента */}
                    <div className="flex items-center justify-between pt-2 border-t border-white/5">
                      <span className="text-[11px] text-slate-400">Мой статус:</span>
                      <div className="flex items-center gap-1.5">
                        {['present', 'late', 'absent'].map(sk => {
                          const isSel = item.my_status === sk;
                          const c = ATTENDANCE_CONFIG[sk];
                          return (
                            <button
                              key={sk}
                              onClick={() => handleQuickAttendance(item.id, sk)}
                              className={`px-2 py-1 rounded-lg text-[10px] font-semibold border transition-all ${
                                isSel ? c.color + ' font-bold' : 'bg-slate-900/60 border-slate-800 text-slate-400'
                              }`}
                            >
                              {c.label}
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  </div>
                ))
              ) : (
                <div className="text-center py-12 text-slate-400 glass-panel rounded-2xl p-6">
                  <Calendar className="w-10 h-10 mx-auto mb-2 text-slate-600" />
                  <p className="text-sm font-medium">На {selectedDate} пар не запланировано</p>
                  {isAdmin && (
                    <button
                      onClick={() => setShowScheduleModal(true)}
                      className="mt-3 px-4 py-2 rounded-xl bg-indigo-600 text-white text-xs font-bold"
                    >
                      + Добавить первую пару
                    </button>
                  )}
                </div>
              )}
            </div>
          </div>
        )}

        {/* ================= Вкладка 4: БАЗА ЗНАНИЙ ================= */}
        {activeTab === 'knowledge' && (
          <div className="space-y-4 animate-fadeIn">
            {/* Поиск и кнопка загрузки (кнопка видна только Старосте) */}
            <div className="flex items-center gap-2">
              <div className="relative flex-1">
                <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
                <input
                  type="text"
                  placeholder="Поиск по конспектам, ДЗ..."
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  className="w-full bg-slate-900/90 border border-slate-800 rounded-xl pl-9 pr-3 py-2 text-xs text-white placeholder-slate-500 focus:outline-none focus:border-indigo-500"
                />
              </div>

              {/* Загрузка файла старостой */}
              {isAdmin && (
                <button
                  onClick={() => {
                    setMaterialForm({
                      title: '',
                      category: 'Конспект',
                      subject_id: subjects[0]?.id || '',
                      schedule_id: '',
                      notify: true,
                      file: null
                    });
                    setShowMaterialModal(true);
                  }}
                  className="px-3 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-bold flex items-center gap-1 shadow-lg shadow-indigo-900/30 whitespace-nowrap"
                >
                  <Upload className="w-4 h-4" />
                  Загрузить
                </button>
              )}
            </div>

            {/* Фильтр по категориям */}
            <div className="flex items-center gap-1.5 overflow-x-auto pb-1 scrollbar-none">
              {CATEGORIES.map(cat => (
                <button
                  key={cat}
                  onClick={() => setSelectedCategory(cat)}
                  className={`px-3 py-1.5 rounded-xl text-xs font-semibold whitespace-nowrap transition-all border ${
                    selectedCategory === cat
                      ? 'bg-indigo-600 text-white border-indigo-500 shadow-md'
                      : 'bg-slate-900/80 text-slate-400 border-slate-800 hover:text-slate-200'
                  }`}
                >
                  {cat}
                </button>
              ))}
            </div>

            {/* Фильтр по дисциплинам */}
            <select
              value={selectedSubjectFilter}
              onChange={(e) => setSelectedSubjectFilter(e.target.value)}
              className="w-full bg-slate-900/90 border border-slate-800 rounded-xl px-3 py-2 text-xs text-slate-300 focus:outline-none focus:border-indigo-500"
            >
              <option value="all">Все дисциплины кафедры ПГС</option>
              {subjects.map(s => (
                <option key={s.id} value={s.id}>{s.name}</option>
              ))}
            </select>

            {/* Список учебных материалов */}
            <div className="space-y-2.5">
              {filteredMaterials && filteredMaterials.length > 0 ? (
                filteredMaterials.map(mat => (
                  <div key={mat.id} className="glass-panel rounded-2xl p-3.5 border border-white/5 space-y-2.5">
                    <div className="flex items-start justify-between">
                      <div className="space-y-1">
                        <div className="flex items-center gap-2">
                          <span className="px-2 py-0.5 rounded-md text-[10px] font-bold bg-indigo-500/20 text-indigo-300 border border-indigo-500/30">
                            {mat.category}
                          </span>
                          <span className="text-[11px] text-slate-400 font-medium">
                            {mat.subject_name}
                          </span>
                        </div>
                        <h4 className="text-sm font-bold text-white">{mat.title}</h4>
                      </div>

                      {isAdmin && (
                        <button
                          onClick={() => handleDeleteMaterial(mat.id)}
                          className="p-1.5 rounded-lg text-slate-400 hover:text-rose-400 hover:bg-slate-800"
                          title="Удалить файл"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>

                    <div className="flex items-center justify-between pt-2 border-t border-white/5 text-[11px] text-slate-400">
                      <span>Загрузил: {mat.uploaded_by}</span>
                      <a
                        href={mat.file_url}
                        target="_blank"
                        rel="noreferrer"
                        className="px-3 py-1 rounded-xl bg-indigo-600/30 hover:bg-indigo-600/50 text-indigo-300 border border-indigo-500/40 font-bold flex items-center gap-1 transition-all"
                      >
                        <Download className="w-3.5 h-3.5" />
                        Открыть / Скачать
                      </a>
                    </div>
                  </div>
                ))
              ) : (
                <div className="text-center py-10 text-slate-400 glass-panel rounded-2xl p-6">
                  <FolderGit2 className="w-8 h-8 mx-auto mb-2 text-slate-600" />
                  <p className="text-sm">Материалы не найдены</p>
                </div>
              )}
            </div>
          </div>
        )}
      </main>

      {/* ================= НИЖНЯЯ НАВИГАЦИЯ (4 ВКЛАДКИ) ================= */}
      <nav className="fixed bottom-0 left-0 right-0 z-40 bg-slate-950/85 backdrop-blur-xl border-t border-white/10 px-4 py-2">
        <div className="max-w-lg mx-auto grid grid-cols-4 gap-1">
          {[
            { id: 'home', label: 'Главная', icon: LayoutDashboard },
            { id: 'journal', label: 'Журнал', icon: ClipboardList },
            { id: 'schedule', label: 'Расписание', icon: Calendar },
            { id: 'knowledge', label: 'База знаний', icon: FolderGit2 }
          ].map(tab => {
            const Icon = tab.icon;
            const isActive = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                onClick={() => setActiveTab(tab.id)}
                className={`flex flex-col items-center justify-center py-1.5 rounded-xl transition-all ${
                  isActive
                    ? 'text-indigo-400 scale-105 font-bold'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                <Icon className={`w-5 h-5 mb-0.5 ${isActive ? 'stroke-[2.5]' : 'stroke-[1.8]'}`} />
                <span className="text-[10px] tracking-tight">{tab.label}</span>
              </button>
            );
          })}
        </div>
      </nav>

      {/* ================= МОДАЛКА: ВХОД ДЛЯ СТАРОСТЫ (ПО ПАРОЛЮ) ================= */}
      {showLoginModal && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-md flex items-center justify-center p-4">
          <div className="glass-dropdown w-full max-w-sm rounded-2xl p-5 border border-indigo-500/30 space-y-4">
            <div className="flex items-center justify-between border-b border-white/10 pb-3">
              <div className="flex items-center gap-2">
                <ShieldCheck className="w-5 h-5 text-indigo-400" />
                <h3 className="text-base font-bold text-white">Вход для старосты</h3>
              </div>
              <button onClick={() => setShowLoginModal(false)} className="text-slate-400 hover:text-white">
                <X className="w-5 h-5" />
              </button>
            </div>

            <p className="text-xs text-slate-300">
              Введите пароль старосты для доступа к управлению парами, ДЗ, журналу и рассылке оповещений.
            </p>

            <form onSubmit={handleAdminLogin} className="space-y-3 text-xs">
              <div>
                <label className="block text-slate-300 font-semibold mb-1">Пароль старосты</label>
                <input
                  type="password"
                  placeholder="Введите пароль..."
                  value={adminPasswordInput}
                  onChange={(e) => setAdminPasswordInput(e.target.value)}
                  required
                  autoFocus
                  className="w-full bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-white focus:outline-none focus:border-indigo-500"
                />
              </div>

              <div className="flex items-center justify-end gap-2 pt-2 border-t border-white/10">
                <button
                  type="button"
                  onClick={() => setShowLoginModal(false)}
                  className="px-4 py-2 rounded-xl bg-slate-800 text-slate-300 font-semibold hover:bg-slate-700"
                >
                  Отмена
                </button>
                <button
                  type="submit"
                  disabled={loginLoading}
                  className="px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white font-bold disabled:opacity-50 flex items-center gap-1.5"
                >
                  <Unlock className="w-3.5 h-3.5" />
                  <span>{loginLoading ? 'Проверка...' : 'Войти'}</span>
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* ================= МОДАЛКА: ДОБАВЛЕНИЕ / РЕДАКТИРОВАНИЕ ПАРЫ ================= */}
      {showScheduleModal && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="glass-dropdown w-full max-w-md rounded-2xl p-5 border border-white/15 space-y-4 max-h-[90vh] overflow-y-auto">
            <div className="flex items-center justify-between border-b border-white/10 pb-3">
              <h3 className="text-base font-bold text-white">
                {editingSchedule ? 'Редактировать пару' : 'Новая пара в расписании'}
              </h3>
              <button onClick={() => setShowScheduleModal(false)} className="text-slate-400 hover:text-white">
                <X className="w-5 h-5" />
              </button>
            </div>

            <form onSubmit={handleSaveSchedule} className="space-y-3 text-xs">
              <div>
                <label className="block text-slate-300 font-semibold mb-1">Предмет</label>
                <select
                  value={scheduleForm.subject_id}
                  onChange={(e) => setScheduleForm({ ...scheduleForm, subject_id: Number(e.target.value) })}
                  required
                  className="w-full bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-white focus:outline-none focus:border-indigo-500"
                >
                  <option value="">Выберите предмет</option>
                  {subjects.map(s => (
                    <option key={s.id} value={s.id}>{s.name}</option>
                  ))}
                </select>
              </div>

              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-slate-300 font-semibold mb-1">Дата</label>
                  <input
                    type="date"
                    value={scheduleForm.date}
                    onChange={(e) => setScheduleForm({ ...scheduleForm, date: e.target.value })}
                    required
                    className="w-full bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-white"
                  />
                </div>
                <div>
                  <label className="block text-slate-300 font-semibold mb-1">Аудитория</label>
                  <input
                    type="text"
                    placeholder="А-402"
                    value={scheduleForm.room}
                    onChange={(e) => setScheduleForm({ ...scheduleForm, room: e.target.value })}
                    required
                    className="w-full bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-white"
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-slate-300 font-semibold mb-1">Начало</label>
                  <input
                    type="time"
                    value={scheduleForm.time_start}
                    onChange={(e) => setScheduleForm({ ...scheduleForm, time_start: e.target.value })}
                    required
                    className="w-full bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-white"
                  />
                </div>
                <div>
                  <label className="block text-slate-300 font-semibold mb-1">Окончание</label>
                  <input
                    type="time"
                    value={scheduleForm.time_end}
                    onChange={(e) => setScheduleForm({ ...scheduleForm, time_end: e.target.value })}
                    required
                    className="w-full bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-white"
                  />
                </div>
              </div>

              <div>
                <label className="block text-slate-300 font-semibold mb-1">Домашнее задание</label>
                <textarea
                  rows={3}
                  placeholder="Задачи, чертежи, страницы учебника..."
                  value={scheduleForm.homework_text}
                  onChange={(e) => setScheduleForm({ ...scheduleForm, homework_text: e.target.value })}
                  className="w-full bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-white"
                />
              </div>

              <label className="flex items-center gap-2 p-2.5 rounded-xl bg-slate-900/60 border border-slate-800 cursor-pointer">
                <input
                  type="checkbox"
                  checked={scheduleForm.notify}
                  onChange={(e) => setScheduleForm({ ...scheduleForm, notify: e.target.checked })}
                  className="w-4 h-4 accent-indigo-500 rounded"
                />
                <span className="text-slate-200 font-medium">📢 Разослать оповещение в Telegram группе</span>
              </label>

              <div className="flex items-center justify-end gap-2 pt-2 border-t border-white/10">
                <button
                  type="button"
                  onClick={() => setShowScheduleModal(false)}
                  className="px-4 py-2 rounded-xl bg-slate-800 text-slate-300 font-semibold hover:bg-slate-700"
                >
                  Отмена
                </button>
                <button
                  type="submit"
                  className="px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white font-bold"
                >
                  Сохранить
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* ================= МОДАЛКА: ЗАГРУЗКА МАТЕРИАЛА (ТОЛЬКО СТАРОСТА) ================= */}
      {showMaterialModal && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="glass-dropdown w-full max-w-md rounded-2xl p-5 border border-white/15 space-y-4 max-h-[90vh] overflow-y-auto">
            <div className="flex items-center justify-between border-b border-white/10 pb-3">
              <h3 className="text-base font-bold text-white">Загрузить учебный материал</h3>
              <button onClick={() => setShowMaterialModal(false)} className="text-slate-400 hover:text-white">
                <X className="w-5 h-5" />
              </button>
            </div>

            <form onSubmit={handleUploadMaterial} className="space-y-3 text-xs">
              <div>
                <label className="block text-slate-300 font-semibold mb-1">Файл</label>
                <input
                  type="file"
                  required
                  onChange={(e) => {
                    const f = e.target.files[0];
                    setMaterialForm({
                      ...materialForm,
                      file: f,
                      title: materialForm.title || (f ? f.name : '')
                    });
                  }}
                  className="w-full text-slate-300 file:mr-3 file:py-2 file:px-3 file:rounded-xl file:border-0 file:text-xs file:font-semibold file:bg-indigo-600 file:text-white hover:file:bg-indigo-500"
                />
              </div>

              <div>
                <label className="block text-slate-300 font-semibold mb-1">Название документа</label>
                <input
                  type="text"
                  placeholder="Лекция 4: Сборные железобетонные перекрытия"
                  value={materialForm.title}
                  onChange={(e) => setMaterialForm({ ...materialForm, title: e.target.value })}
                  required
                  className="w-full bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-white"
                />
              </div>

              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-slate-300 font-semibold mb-1">Категория</label>
                  <select
                    value={materialForm.category}
                    onChange={(e) => setMaterialForm({ ...materialForm, category: e.target.value })}
                    className="w-full bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-white"
                  >
                    {CATEGORIES.filter(c => c !== 'Все').map(cat => (
                      <option key={cat} value={cat}>{cat}</option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-slate-300 font-semibold mb-1">Предмет</label>
                  <select
                    value={materialForm.subject_id}
                    onChange={(e) => setMaterialForm({ ...materialForm, subject_id: e.target.value })}
                    required
                    className="w-full bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-white"
                  >
                    <option value="">Выберите предмет</option>
                    {subjects.map(s => (
                      <option key={s.id} value={s.id}>{s.name}</option>
                    ))}
                  </select>
                </div>
              </div>

              <label className="flex items-center gap-2 p-2.5 rounded-xl bg-slate-900/60 border border-slate-800 cursor-pointer">
                <input
                  type="checkbox"
                  checked={materialForm.notify}
                  onChange={(e) => setMaterialForm({ ...materialForm, notify: e.target.checked })}
                  className="w-4 h-4 accent-indigo-500 rounded"
                />
                <span className="text-slate-200 font-medium">📢 Уведомить всю группу в Telegram (notify=true)</span>
              </label>

              <div className="flex items-center justify-end gap-2 pt-2 border-t border-white/10">
                <button
                  type="button"
                  onClick={() => setShowMaterialModal(false)}
                  className="px-4 py-2 rounded-xl bg-slate-800 text-slate-300 font-semibold hover:bg-slate-700"
                >
                  Отмена
                </button>
                <button
                  type="submit"
                  disabled={uploading}
                  className="px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white font-bold disabled:opacity-50"
                >
                  {uploading ? 'Загрузка...' : 'Загрузить файл'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
{/* ================= МОДАЛКА: ОБЯЗАТЕЛЬНЫЙ ВВОД ФИО ПРИ ПЕРВОМ ВХОДЕ ================= */}
   {user && !user.profile_completed && (
     <div className="fixed inset-0 z-50 bg-black/85 backdrop-blur-md flex items-center justify-center p-4">
       <div className="glass-dropdown w-full max-w-sm rounded-2xl p-5 border border-indigo-500/40 space-y-4">
         <div className="flex items-center gap-2 border-b border-white/10 pb-3">
           <UserCheck className="w-5 h-5 text-indigo-400" />
           <h3 className="text-base font-bold text-white">Представьтесь для журнала</h3>
         </div>

         <p className="text-xs text-slate-300 leading-relaxed">
           Укажите ваши <b>Фамилию, Имя и Отчество</b>, чтобы староста видел вас в журнале группы <b>{groupName}</b> и отчётах.
         </p>

         <form onSubmit={handleSaveProfile} className="space-y-3 text-xs">
           <div>
             <label className="block text-slate-300 font-semibold mb-1">ФИО полностью</label>
             <input
               type="text"
               placeholder="Например: Иванов Иван Иванович"
               value={fioInput}
               onChange={(e) => setFioInput(e.target.value)}
               required
               autoFocus
               className="w-full bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-white focus:outline-none focus:border-indigo-500"
             />
           </div>

           <button
             type="submit"
             disabled={fioSaving}
             className="w-full py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white font-bold disabled:opacity-50"
           >
             {fioSaving ? 'Сохранение...' : 'Сохранить и войти'}
           </button>
         </form>
       </div>
     </div>
   )}

   {/* ================= МОДАЛКА: ДОБАВЛЕНИЕ СТУДЕНТА СТАРОСТОЙ ================= */}
   {showAddStudentModal && (
     <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-md flex items-center justify-center p-4">
       <div className="glass-dropdown w-full max-w-sm rounded-2xl p-5 border border-indigo-500/30 space-y-4">
         <div className="flex items-center justify-between border-b border-white/10 pb-3">
           <h3 className="text-base font-bold text-white">Добавить студента</h3>
           <button onClick={() => setShowAddStudentModal(false)} className="text-slate-400 hover:text-white">
             <X className="w-5 h-5" />
           </button>
         </div>

         <form onSubmit={handleAddManualStudent} className="space-y-3 text-xs">
           <div>
             <label className="block text-slate-300 font-semibold mb-1">ФИО одногруппника</label>
             <input
               type="text"
               placeholder="Петрова Анна Сергеевна"
               value={newStudentFio}
               onChange={(e) => setNewStudentFio(e.target.value)}
               required
               autoFocus
               className="w-full bg-slate-900 border border-slate-700 rounded-xl p-2.5 text-white focus:outline-none focus:border-indigo-500"
             />
           </div>

           <div className="flex items-center justify-end gap-2 pt-2 border-t border-white/10">
             <button
               type="button"
               onClick={() => setShowAddStudentModal(false)}
               className="px-4 py-2 rounded-xl bg-slate-800 text-slate-300 font-semibold"
             >
               Отмена
             </button>
             <button
               type="submit"
               disabled={addingStudent}
               className="px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white font-bold disabled:opacity-50"
             >
               {addingStudent ? 'Добавление...' : 'Добавить'}
             </button>
           </div>
         </form>
       </div>
     </div>
   )}
      {/* ================= TOAST NOTIFICATION ================= */}
      {toast && (
        <div className="fixed top-16 left-1/2 -translate-x-1/2 z-50 px-4 py-2.5 rounded-2xl glass-dropdown shadow-2xl border border-white/20 text-xs font-semibold text-white animate-bounce flex items-center gap-2">
          <Sparkles className="w-4 h-4 text-indigo-400" />
          <span>{toast.message}</span>
        </div>
      )}
    </div>
  );
}
