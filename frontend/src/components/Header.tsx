import { useState } from 'react';
import { Check, Plus, Trash2, Users, X } from 'lucide-react';
import type { MainTab, TeamConfig } from '../types';

interface HeaderProps {
  activeTab: MainTab;
  onTabChange: (tab: MainTab) => void;
  team: TeamConfig;
  onSaveTeam: (cfg: TeamConfig) => Promise<void>;
  serverOnline: boolean;
}

export function Header({
  activeTab,
  onTabChange,
  team,
  onSaveTeam,
  serverOnline,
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
      <header className="h-12 shrink-0 border-b border-[#E4E4E7] bg-white px-4 flex items-center justify-between gap-3 select-none">
        {/* Left: Minimal geometric logo + App Name */}
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="flex h-6 w-6 shrink-0 items-center justify-center rounded bg-[#0F172A] text-white">
            <svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true">
              <rect x="1.5" y="1.5" width="6" height="8" stroke="currentColor" strokeWidth="1.5" />
              <rect x="9.5" y="1.5" width="5" height="5" fill="currentColor" />
              <rect x="9.5" y="8.5" width="5" height="6" stroke="currentColor" strokeWidth="1.5" />
              <line x1="1.5" y1="12.5" x2="7.5" y2="12.5" stroke="currentColor" strokeWidth="1.5" />
            </svg>
          </div>
          <span className="truncate text-[15px] font-bold tracking-tight text-[#0F172A]">
            SPaDe Cutting Plan
          </span>
        </div>

        {/* Center: Clean segmented tab switcher */}
        <div
          role="tablist"
          aria-label="Chế độ chức năng"
          className="flex shrink-0 items-center rounded-md border border-[#E4E4E7] bg-[#F4F5F7] p-0.5"
        >
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'cutting_plan'}
            onClick={() => onTabChange('cutting_plan')}
            className={`rounded-[4px] px-3.5 py-1 text-[13px] font-semibold cursor-pointer whitespace-nowrap ${
              activeTab === 'cutting_plan'
                ? 'bg-[#0F172A] text-white'
                : 'text-[#475569] hover:text-[#0F172A]'
            }`}
          >
            Lập Kế hoạch Cắt
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'single_marker'}
            title="Yêu cầu phụ 1.3: Giác riêng 1 sơ đồ khi đã nhập sẵn hoặc để phần mềm gợi ý số bộ từng size"
            onClick={() => onTabChange('single_marker')}
            className={`rounded-[4px] px-3.5 py-1 text-[13px] font-semibold cursor-pointer whitespace-nowrap ${
              activeTab === 'single_marker'
                ? 'bg-[#0F172A] text-white'
                : 'text-[#475569] hover:text-[#0F172A]'
            }`}
          >
            Giác 1 Sơ đồ
          </button>
        </div>

        {/* Right: Team info button (only show offline warning if backend disconnects) */}
        <div className="flex shrink-0 items-center gap-2">
          {!serverOnline && (
            <span className="inline-flex h-7 items-center gap-1.5 rounded-md border border-[#DC2626]/30 bg-[#FEF2F2] px-2 text-[11px] font-medium text-[#DC2626]">
              <span className="h-2 w-2 rounded-full bg-[#DC2626]" />
              Mất kết nối máy chủ
            </span>
          )}
          <button
            type="button"
            onClick={openTeamModal}
            title="Xem / chỉnh sửa họ tên & MSSV thành viên đội thi"
            className="inline-flex h-7 items-center gap-1.5 rounded-md border border-[#E4E4E7] bg-white px-2.5 text-xs font-medium text-[#334155] hover:bg-[#F4F5F7] hover:text-[#0F172A] transition-colors cursor-pointer"
          >
            <Users className="h-3.5 w-3.5 text-[#64748B]" />
            <span>{team.team_name}</span>
          </button>
        </div>
      </header>

      {/* Team Info Modal */}
      {teamModalOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/30 p-4 backdrop-blur-[1px]"
          onMouseDown={(e) => {
            if (e.target === e.currentTarget) setTeamModalOpen(false);
          }}
        >
          <div className="w-full max-w-lg rounded-lg border border-[#E4E4E7] bg-white shadow-xl">
            <div className="flex items-center justify-between border-b border-[#E4E4E7] px-4 py-3">
              <h3 className="text-sm font-semibold text-[#0F172A]">
                Thông tin Đội thi (hiển thị trên Báo cáo Cutting Plan)
              </h3>
              <button
                type="button"
                onClick={() => setTeamModalOpen(false)}
                className="rounded p-1 text-[#64748B] hover:bg-[#F4F5F7] cursor-pointer"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="space-y-3 p-4">
              <div className="grid grid-cols-2 gap-2.5">
                <div>
                  <label className="mb-1 block text-[11px] font-medium text-[#64748B]">Tên đội thi</label>
                  <input
                    type="text"
                    value={draftTeam.team_name}
                    onChange={(e) => setDraftTeam({ ...draftTeam, team_name: e.target.value })}
                    className="h-8 w-full rounded-md border border-[#E4E4E7] px-2.5 text-xs focus:border-[#0F172A] focus:outline-none"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] font-medium text-[#64748B]">Cuộc thi</label>
                  <input
                    type="text"
                    value={draftTeam.competition}
                    onChange={(e) => setDraftTeam({ ...draftTeam, competition: e.target.value })}
                    className="h-8 w-full rounded-md border border-[#E4E4E7] px-2.5 text-xs focus:border-[#0F172A] focus:outline-none"
                  />
                </div>
              </div>

              <div>
                <div className="mb-1.5 flex items-center justify-between">
                  <span className="text-[11px] font-medium text-[#64748B]">Thành viên (Họ tên · MSSV)</span>
                  <button
                    type="button"
                    onClick={() =>
                      setDraftTeam({
                        ...draftTeam,
                        members: [...draftTeam.members, { full_name: '', student_id: '', role: '' }],
                      })
                    }
                    className="inline-flex items-center gap-1 rounded border border-[#E4E4E7] px-2 py-0.5 text-[11px] font-medium text-[#0F172A] hover:bg-[#F4F5F7] cursor-pointer"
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
                        className="h-8 flex-1 rounded-md border border-[#E4E4E7] px-2 text-xs focus:border-[#0F172A] focus:outline-none"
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
                        className="h-8 w-24 rounded-md border border-[#E4E4E7] px-2 font-mono text-xs focus:border-[#0F172A] focus:outline-none"
                      />
                      <button
                        type="button"
                        onClick={() => {
                          const next = draftTeam.members.filter((_, i) => i !== idx);
                          setDraftTeam({ ...draftTeam, members: next });
                        }}
                        className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-[#E4E4E7] text-[#64748B] hover:bg-[#FEF2F2] hover:text-[#DC2626] cursor-pointer"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            </div>
            <div className="flex items-center justify-end gap-2 border-t border-[#E4E4E7] bg-[#FAFAFA] px-4 py-2.5">
              <button
                type="button"
                onClick={() => setTeamModalOpen(false)}
                className="h-8 rounded-md border border-[#E4E4E7] bg-white px-3 text-xs font-medium text-[#475569] hover:bg-[#F4F5F7] cursor-pointer"
              >
                Đóng
              </button>
              <button
                type="button"
                disabled={savingTeam}
                onClick={handleSaveTeam}
                className="inline-flex h-8 items-center gap-1.5 rounded-md bg-[#0F172A] px-3 text-xs font-semibold text-white hover:bg-[#1E293B] cursor-pointer"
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
