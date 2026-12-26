import { useState } from 'react';
import { Check, Plus, ShieldCheck, Trash2, Users, X } from 'lucide-react';
import type { MainTab, TeamConfig } from '../types';

interface HeaderProps {
  activeTab: MainTab;
  onTabChange: (tab: MainTab) => void;
  team: TeamConfig;
  onSaveTeam: (cfg: TeamConfig) => Promise<void>;
  serverOnline: boolean;
  cpuCount: number;
}

export function Header({
  activeTab,
  onTabChange,
  team,
  onSaveTeam,
  serverOnline,
  cpuCount,
}: HeaderProps) {
  const [teamModalOpen, setTeamModalOpen] = useState(false);
  const [aiModalOpen, setAiModalOpen] = useState(false);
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
        {/* Left: Minimal geometric logo + SPaDe Cutting Plan + subtle Final 2026 badge */}
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="flex h-6 w-6 shrink-0 items-center justify-center rounded bg-[#0F172A] text-white">
            <svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true">
              <rect x="1.5" y="1.5" width="6" height="8" stroke="currentColor" strokeWidth="1.5" />
              <rect x="9.5" y="1.5" width="5" height="5" fill="currentColor" />
              <rect x="9.5" y="8.5" width="5" height="6" stroke="currentColor" strokeWidth="1.5" />
              <line x1="1.5" y1="12.5" x2="7.5" y2="12.5" stroke="currentColor" strokeWidth="1.5" />
            </svg>
          </div>
          <span className="truncate text-[13px] font-semibold tracking-tight text-[#0F172A]">
            SPaDe Cutting Plan
          </span>
          <span className="hidden sm:inline-flex shrink-0 rounded border border-[#E4E4E7] bg-[#F4F5F7] px-1.5 py-0.5 font-mono text-[10px] font-medium text-[#64748B]">
            Final 2026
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
            className={`rounded-[4px] px-3 py-1 text-xs font-medium cursor-pointer whitespace-nowrap ${
              activeTab === 'cutting_plan'
                ? 'bg-[#0F172A] text-white'
                : 'text-[#64748B] hover:text-[#0F172A]'
            }`}
          >
            Lập Kế hoạch Cắt
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'single_marker'}
            onClick={() => onTabChange('single_marker')}
            className={`rounded-[4px] px-3 py-1 text-xs font-medium cursor-pointer whitespace-nowrap ${
              activeTab === 'single_marker'
                ? 'bg-[#0F172A] text-white'
                : 'text-[#64748B] hover:text-[#0F172A]'
            }`}
          >
            Giác theo Tỷ lệ Cỡ
          </button>
        </div>

        {/* Right: Team badge + Responsible AI shield icon + live status dot */}
        <div className="flex shrink-0 items-center gap-1.5">
          <button
            type="button"
            onClick={openTeamModal}
            title="Chỉnh sửa thông tin đội thi"
            className="inline-flex h-7 items-center gap-1.5 rounded-md border border-[#E4E4E7] bg-white px-2.5 text-xs font-medium text-[#334155] hover:bg-[#F4F5F7] hover:text-[#0F172A] transition-colors cursor-pointer"
          >
            <Users className="h-3.5 w-3.5 text-[#64748B]" />
            <span className="hidden sm:inline">{team.team_name}</span>
          </button>

          <button
            type="button"
            onClick={() => setAiModalOpen(true)}
            title="Minh bạch AI & Tuân thủ (Responsible AI)"
            aria-label="Minh bạch AI & Tuân thủ"
            className="inline-flex h-7 items-center gap-1 rounded-md border border-[#E4E4E7] bg-white px-2 text-xs font-medium text-[#334155] hover:bg-[#F4F5F7] hover:text-[#0F172A] transition-colors cursor-pointer"
          >
            <ShieldCheck className="h-3.5 w-3.5 text-[#059669]" />
            <span className="hidden xl:inline">Minh bạch AI</span>
          </button>

          <div
            title={serverOnline ? `Backend Online · ${cpuCount} CPU cores · Rust SPaDe SIMD` : 'Mất kết nối backend'}
            className="inline-flex h-7 items-center gap-1.5 rounded-md border border-[#E4E4E7] bg-white px-2 font-mono text-[11px] text-[#475569] tabular-nums"
          >
            <span
              className={`h-2 w-2 rounded-full ${serverOnline ? 'bg-[#059669]' : 'bg-[#DC2626]'}`}
            />
            <span className="hidden md:inline">{serverOnline ? `${cpuCount}T` : 'Off'}</span>
          </div>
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

      {/* Responsible AI Modal */}
      {aiModalOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/30 p-4 backdrop-blur-[1px]"
          onMouseDown={(e) => {
            if (e.target === e.currentTarget) setAiModalOpen(false);
          }}
        >
          <div className="w-full max-w-xl rounded-lg border border-[#E4E4E7] bg-white shadow-xl">
            <div className="flex items-center justify-between border-b border-[#E4E4E7] px-4 py-3">
              <div className="flex items-center gap-2">
                <ShieldCheck className="h-4 w-4 text-[#059669]" />
                <h3 className="text-sm font-semibold text-[#0F172A]">
                  Minh bạch AI &amp; Tuân thủ (Responsible AI)
                </h3>
              </div>
              <button
                type="button"
                onClick={() => setAiModalOpen(false)}
                className="rounded p-1 text-[#64748B] hover:bg-[#F4F5F7] cursor-pointer"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="space-y-3 p-4 text-xs leading-relaxed text-[#334155]">
              <div>
                <div className="font-semibold text-[#0F172A]">
                  1. Thuật toán tối ưu toán học minh bạch &amp; kiểm chứng được
                </div>
                <p className="mt-1">
                  Hệ thống sử dụng <strong>Quy hoạch nguyên hỗn hợp (MILP · SciPy HiGHS)</strong> kết hợp
                  lõi giác sơ đồ hình học <strong>Rust SPaDe (Sparrow + jagua-rs SIMD)</strong> tìm cực tiểu
                  chiều dài sơ đồ, sau đó hậu kiểm độc lập bằng <strong>Validator float64 (ε = 0.01 mm)</strong>.
                </p>
              </div>
              <div>
                <div className="font-semibold text-[#0F172A]">
                  2. Bảo mật dữ liệu rập cục bộ 100%
                </div>
                <p className="mt-1">
                  Mọi file rập thiết kế và đơn hàng được xử lý hoàn toàn cục bộ trên máy chủ nội bộ, không gửi
                  dữ liệu ra bên ngoài và không sử dụng để huấn luyện mô hình bên thứ ba.
                </p>
              </div>
              <div>
                <div className="font-semibold text-[#0F172A]">3. Giấy phép mã nguồn mở</div>
                <p className="mt-1 font-mono text-[11px] text-[#64748B]">
                  Sparrow 0.3.0 (MIT) · jagua-rs 2.0.0 (MPL-2.0) · SciPy/HiGHS (BSD/MIT) · Shapely (BSD) ·
                  FastAPI (MIT) · React &amp; Tailwind CSS (MIT).
                </p>
              </div>
            </div>
            <div className="flex justify-end border-t border-[#E4E4E7] bg-[#FAFAFA] px-4 py-2.5">
              <button
                type="button"
                onClick={() => setAiModalOpen(false)}
                className="h-8 rounded-md bg-[#0F172A] px-3.5 text-xs font-semibold text-white hover:bg-[#1E293B] cursor-pointer"
              >
                Đã hiểu
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
