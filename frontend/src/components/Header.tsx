import { useState } from 'react';
import { Check, Plus, Trash2, Users, X } from 'lucide-react';
import type { MainTab, TeamConfig } from '../types';

interface HeaderProps {
  activeTab: MainTab;
  onTabChange: (tab: MainTab) => void;
  team: TeamConfig;
  onSaveTeam: (cfg: TeamConfig) => Promise<void>;
  serverOnline: boolean;
  datasetName?: string;
  fabricWidth?: number | null;
}

export function Header({
  activeTab,
  onTabChange,
  team,
  onSaveTeam,
  serverOnline,
  datasetName,
  fabricWidth,
}: HeaderProps) {
  const [teamModalOpen, setTeamModalOpen] = useState(false);
  const [draftTeam, setDraftTeam] = useState<TeamConfig>(team);
  const [savingTeam, setSavingTeam] = useState(false);

  const openTeamModal = () => {
    setDraftTeam(JSON.parse(JSON.stringify(team)));
    setTeamModalOpen(true);
  };

  const handleSaveTeam = async () => {
    setSavingTeam(true);
    try {
      await onSaveTeam(draftTeam);
      setTeamModalOpen(false);
    } finally {
      setSavingTeam(false);
    }
  };

  return (
    <>
      <header className="h-11 shrink-0 border-b border-(--border-subtle) bg-(--bg-surface) pl-0 pr-3.5 flex items-center select-none">
        {/* Left: 312px Brand Cell aligned with Left Inspector vertical hairline */}
        <div className="flex h-full shrink-0 lg:w-[312px] items-center gap-2 px-3.5 lg:border-r lg:border-(--border-subtle)">
          <div className="flex h-5 w-5 shrink-0 items-center justify-center rounded-[4px] border border-(--border-default) bg-(--bg-subtle) text-(--text-primary)">
            <svg width="12" height="12" viewBox="0 0 16 16" fill="none" aria-hidden="true">
              <rect x="1.5" y="1.5" width="6" height="8" stroke="currentColor" strokeWidth="1.6" />
              <rect x="9.5" y="1.5" width="5" height="5" fill="currentColor" />
              <rect x="9.5" y="8.5" width="5" height="6" stroke="currentColor" strokeWidth="1.6" />
              <line x1="1.5" y1="12.5" x2="7.5" y2="12.5" stroke="currentColor" strokeWidth="1.6" />
            </svg>
          </div>
          <div className="flex items-baseline gap-1.5 min-w-0 truncate">
            <span className="text-[13.5px] font-semibold tracking-[-0.01em] text-(--text-primary)">
              SPaDe
            </span>
            <span className="truncate text-[12.5px] font-normal text-(--text-muted)">
              Cutting Plan
            </span>
          </div>
        </div>

        {/* Right of divider: Mode Switcher + Workspace Context & Team Button */}
        <div className="flex flex-1 min-w-0 items-center justify-between gap-3 pl-3.5">
          {/* Recessed Segmented Mode Switcher (quiet selected state, zero dark fill) */}
          <div
            role="tablist"
            aria-label="Chế độ chức năng"
            className="flex h-7 shrink-0 items-center gap-0.5 rounded-md border border-(--border-default) bg-(--selected-track-bg) p-0.5"
          >
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'cutting_plan'}
              onClick={() => onTabChange('cutting_plan')}
              className={`h-full rounded-[4px] px-3 text-[12px] transition-colors cursor-pointer whitespace-nowrap ${
                activeTab === 'cutting_plan'
                  ? 'border border-(--border-default) bg-(--selected-tab-bg) font-semibold text-(--text-primary) shadow-[0_1px_1px_rgba(17,24,39,0.05)]'
                  : 'border border-transparent font-medium text-(--text-secondary) hover:text-(--text-primary)'
              }`}
            >
              Lập Kế hoạch Cắt
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'single_marker'}
              title="Giác sơ đồ khi đã nhập sẵn hoặc để phần mềm tự gợi ý số bộ từng cỡ"
              onClick={() => onTabChange('single_marker')}
              className={`h-full rounded-[4px] px-3 text-[12px] transition-colors cursor-pointer whitespace-nowrap ${
                activeTab === 'single_marker'
                  ? 'border border-(--border-default) bg-(--selected-tab-bg) font-semibold text-(--text-primary) shadow-[0_1px_1px_rgba(17,24,39,0.05)]'
                  : 'border border-transparent font-medium text-(--text-secondary) hover:text-(--text-primary)'
              }`}
            >
              Giác theo tỷ lệ cỡ
            </button>
          </div>

          {/* Right Utility Cluster: Workspace Context + Team Modal Button */}
          <div className="flex shrink-0 items-center gap-2 min-w-0">
            {!serverOnline ? (
              <span className="inline-flex h-7 items-center gap-1.5 rounded-md border border-(--status-err-bd) bg-(--status-err-bg) px-2 text-[11px] font-medium text-(--status-err) whitespace-nowrap">
                <span className="h-1.5 w-1.5 rounded-full bg-(--status-err)" />
                Mất kết nối máy chủ
              </span>
            ) : datasetName ? (
              <span
                title={`Dữ liệu đang mở: ${datasetName}${fabricWidth ? ` · Khổ vải W = ${fabricWidth} mm` : ''}`}
                className="hidden sm:inline-flex h-7 max-w-[230px] items-center gap-1.5 rounded-md border border-(--border-subtle) bg-(--bg-subtle) px-2.5 num-tech text-[11px] text-(--text-secondary)"
              >
                <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-(--status-ok)" />
                <span className="truncate font-medium text-(--text-primary)">{datasetName}</span>
                {fabricWidth != null && (
                  <span className="shrink-0 text-(--text-muted)">· W {fabricWidth}</span>
                )}
              </span>
            ) : null}

            <button
              type="button"
              onClick={openTeamModal}
              title="Xem / chỉnh sửa họ tên & MSSV thành viên đội thi"
              className="inline-flex h-7 shrink-0 items-center gap-1.5 rounded-md border border-(--border-default) bg-(--bg-surface) px-2.5 text-xs font-medium text-(--text-secondary) hover:border-(--border-strong) hover:bg-(--bg-hover) hover:text-(--text-primary) transition-colors cursor-pointer whitespace-nowrap"
            >
              <Users className="h-3.5 w-3.5 text-(--text-muted)" />
              <span>{team.team_name}</span>
            </button>
          </div>
        </div>
      </header>

      {/* Team Info Modal */}
      {teamModalOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/25 p-4 backdrop-blur-[1px]"
          onMouseDown={(e) => {
            if (e.target === e.currentTarget) setTeamModalOpen(false);
          }}
        >
          <div className="w-full max-w-lg rounded-lg border border-(--border-default) bg-(--bg-surface) shadow-xl overflow-hidden">
            <div className="flex items-center justify-between border-b border-(--border-subtle) bg-(--bg-subtle) px-4 py-3">
              <h3 className="text-[13px] font-semibold text-(--text-primary)">
                Thông tin Đội thi (hiển thị trên Báo cáo Cutting Plan)
              </h3>
              <button
                type="button"
                onClick={() => setTeamModalOpen(false)}
                aria-label="Đóng"
                className="rounded p-1 text-(--text-muted) hover:bg-(--bg-hover) hover:text-(--text-primary) cursor-pointer"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="space-y-3 p-4">
              <div className="grid grid-cols-2 gap-2.5">
                <div>
                  <label className="mb-1 block text-[11.5px] font-medium text-(--text-secondary)">
                    Tên đội thi
                  </label>
                  <input
                    type="text"
                    value={draftTeam.team_name}
                    onChange={(e) => setDraftTeam({ ...draftTeam, team_name: e.target.value })}
                    className="h-8 w-full rounded-md border border-(--border-default) bg-(--bg-surface) px-2.5 text-xs text-(--text-primary) hover:border-(--border-strong) focus:border-(--accent) focus:outline-none focus:ring-2 focus:ring-(--accent-ring)"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11.5px] font-medium text-(--text-secondary)">
                    Cuộc thi
                  </label>
                  <input
                    type="text"
                    value={draftTeam.competition}
                    onChange={(e) => setDraftTeam({ ...draftTeam, competition: e.target.value })}
                    className="h-8 w-full rounded-md border border-(--border-default) bg-(--bg-surface) px-2.5 text-xs text-(--text-primary) hover:border-(--border-strong) focus:border-(--accent) focus:outline-none focus:ring-2 focus:ring-(--accent-ring)"
                  />
                </div>
              </div>

              <div>
                <div className="mb-1.5 flex items-center justify-between">
                  <span className="text-[11.5px] font-medium text-(--text-secondary)">
                    Thành viên (Họ tên · MSSV)
                  </span>
                  <button
                    type="button"
                    onClick={() =>
                      setDraftTeam({
                        ...draftTeam,
                        members: [...draftTeam.members, { full_name: '', student_id: '', role: '' }],
                      })
                    }
                    className="inline-flex items-center gap-1 rounded border border-(--border-default) bg-(--bg-surface) px-2 py-0.5 text-[11px] font-medium text-(--text-primary) hover:bg-(--bg-hover) cursor-pointer"
                  >
                    <Plus className="h-3 w-3" /> Thêm
                  </button>
                </div>
                <div className="max-h-52 space-y-1.5 overflow-y-auto">
                  {draftTeam.members.map((m, idx) => (
                    <div key={idx} className="flex items-center gap-1.5">
                      <input
                        type="text"
                        placeholder="Họ và tên"
                        value={m.full_name}
                        onChange={(e) => {
                          const next = [...draftTeam.members];
                          next[idx] = { ...next[idx], full_name: e.target.value };
                          setDraftTeam({ ...draftTeam, members: next });
                        }}
                        className="h-8 flex-1 rounded-md border border-(--border-default) bg-(--bg-surface) px-2 text-xs text-(--text-primary) focus:border-(--accent) focus:outline-none focus:ring-2 focus:ring-(--accent-ring)"
                      />
                      <input
                        type="text"
                        placeholder="MSSV"
                        value={m.student_id}
                        onChange={(e) => {
                          const next = [...draftTeam.members];
                          next[idx] = { ...next[idx], student_id: e.target.value };
                          setDraftTeam({ ...draftTeam, members: next });
                        }}
                        className="h-8 w-24 rounded-md border border-(--border-default) bg-(--bg-surface) px-2 num-tech text-xs text-(--text-primary) focus:border-(--accent) focus:outline-none focus:ring-2 focus:ring-(--accent-ring)"
                      />
                      <button
                        type="button"
                        aria-label="Xóa thành viên"
                        onClick={() => {
                          const next = draftTeam.members.filter((_, i) => i !== idx);
                          setDraftTeam({ ...draftTeam, members: next });
                        }}
                        className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-(--border-default) text-(--text-muted) hover:border-(--status-err-bd) hover:bg-(--status-err-bg) hover:text-(--status-err) cursor-pointer"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            </div>
            <div className="flex items-center justify-end gap-2 border-t border-(--border-subtle) bg-(--bg-subtle) px-4 py-2.5">
              <button
                type="button"
                onClick={() => setTeamModalOpen(false)}
                className="h-8 rounded-md border border-(--border-default) bg-(--bg-surface) px-3 text-xs font-medium text-(--text-secondary) hover:bg-(--bg-hover) hover:text-(--text-primary) cursor-pointer"
              >
                Đóng
              </button>
              <button
                type="button"
                disabled={savingTeam}
                onClick={handleSaveTeam}
                className="inline-flex h-8 items-center gap-1.5 rounded-md bg-(--accent) px-3 text-xs font-semibold text-white hover:bg-(--accent-hover) active:bg-(--accent-active) disabled:opacity-50 cursor-pointer"
              >
                <Check className="h-3.5 w-3.5" />
                <span>Lưu</span>
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
