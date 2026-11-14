import { useMemo, useState } from 'react';
import { ChevronDown, ChevronRight, Download, RotateCcw, Search } from 'lucide-react';
import {
  DEFECT_REGISTER,
  FORENSIC_PROBES,
  LEGACY_RECONCILIATION,
  REGRESSION_SUITES,
  RELEASE_ARTIFACTS,
  SAFETY_BOUNDARIES,
  type DefectSeverity,
  type RepairBatch,
} from './data/rc3AuditData';

const BATCH_OPTIONS: Array<'All' | RepairBatch> = [
  'All',
  'Batch 1: Numerical Safety & Gates',
  'Batch 2: Accounting & Database',
  'Batch 3: Order & OHLCV Validation',
  'Batch 4: Timing & Backtesting',
  'Batch 5: API & Security',
  'Batch 6: Concurrency & Hardening',
];

const SEVERITY_OPTIONS: Array<'All' | DefectSeverity> = ['All', 'Critical', 'High', 'Medium', 'Low'];

function severityTextColor(sev: DefectSeverity): string {
  switch (sev) {
    case 'Critical':
      return 'text-red-700 font-semibold';
    case 'High':
      return 'text-amber-700 font-semibold';
    case 'Medium':
      return 'text-slate-700 font-medium';
    case 'Low':
      return 'text-slate-500 font-medium';
  }
}

export default function App() {
  const [severityFilter, setSeverityFilter] = useState<'All' | DefectSeverity>('All');
  const [batchFilter, setBatchFilter] = useState<'All' | RepairBatch>('All');
  const [searchQuery, setSearchQuery] = useState('');
  const [expandedId, setExpandedId] = useState<string>('QX-01');
  const [verificationTab, setVerificationTab] = useState<'regression' | 'forensic'>('regression');

  const filteredDefects = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return DEFECT_REGISTER.filter((item) => {
      if (severityFilter !== 'All' && item.severity !== severityFilter) return false;
      if (batchFilter !== 'All' && item.batch !== batchFilter) return false;
      if (!q) return true;
      return (
        item.id.toLowerCase().includes(q) ||
        item.title.toLowerCase().includes(q) ||
        item.targetFile.toLowerCase().includes(q) ||
        item.targetSymbol.toLowerCase().includes(q) ||
        item.rootCause.toLowerCase().includes(q) ||
        item.rc3Repair.toLowerCase().includes(q)
      );
    });
  }, [severityFilter, batchFilter, searchQuery]);

  const severityCounts = useMemo(() => {
    const counts = { Critical: 0, High: 0, Medium: 0, Low: 0 };
    for (const d of DEFECT_REGISTER) {
      counts[d.severity] += 1;
    }
    return counts;
  }, []);

  const resetFilters = () => {
    setSeverityFilter('All');
    setBatchFilter('All');
    setSearchQuery('');
  };

  const handleExportAuditJson = () => {
    const payload = {
      release: 'QUANTEX_ULTIMATE_PAPER_CANDIDATE_20261112_RC3',
      baseline_rc2_tree_sha256: RELEASE_ARTIFACTS.rc2PristineTreeSha256,
      baseline_rc2_file_count: RELEASE_ARTIFACTS.rc2PristineFileCount,
      operating_mode: 'PAPER ONLY - public market data + simulated execution',
      initial_validation_market: 'BTC/USDT (5m baseline, multi-timeframe preserved)',
      defects_remediated: DEFECT_REGISTER.length,
      regression_suites_passed: REGRESSION_SUITES.length,
      defects: DEFECT_REGISTER,
      legacy_reconciliation: LEGACY_RECONCILIATION,
      regression_suites: REGRESSION_SUITES,
      forensic_probes: FORENSIC_PROBES,
      safety_boundaries: SAFETY_BOUNDARIES,
    };
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = 'QUANTEX_RC3_Audit_Summary.json';
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      {/* Three-Zone Top Bar */}
      <header className="sticky top-0 z-20 border-b border-slate-200 bg-white">
        <div className="mx-auto flex h-16 max-w-[1360px] items-center justify-between gap-8 px-6 lg:px-10">
          <a
            href="#overview"
            className="font-display text-lg font-bold tracking-tight text-slate-900 whitespace-nowrap shrink-0"
          >
            QUANTEX RC3 Workbench
          </a>

          <nav
            aria-label="Primary sections"
            className="hidden md:flex items-center gap-7 text-sm font-medium text-slate-600"
          >
            <a
              href="#overview"
              className="hover:text-slate-900 hover:underline underline-offset-4 transition-colors whitespace-nowrap shrink-0"
            >
              Overview
            </a>
            <a
              href="#defects"
              className="hover:text-slate-900 hover:underline underline-offset-4 transition-colors whitespace-nowrap shrink-0"
            >
              Defect Ledger
            </a>
            <a
              href="#verification"
              className="hover:text-slate-900 hover:underline underline-offset-4 transition-colors whitespace-nowrap shrink-0"
            >
              Verification
            </a>
            <a
              href="#safety"
              className="hover:text-slate-900 hover:underline underline-offset-4 transition-colors whitespace-nowrap shrink-0"
            >
              Safety &amp; Integrity
            </a>
            <a
              href="#artifacts"
              className="hover:text-slate-900 hover:underline underline-offset-4 transition-colors whitespace-nowrap shrink-0"
            >
              Release Artifacts
            </a>
          </nav>

          <div className="flex items-center shrink-0">
            <button
              type="button"
              onClick={handleExportAuditJson}
              className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-slate-900 transition-colors whitespace-nowrap shrink-0 cursor-pointer"
            >
              <Download className="h-4 w-4" aria-hidden="true" />
              <span>Export Audit JSON</span>
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-[1360px] px-6 py-10 lg:px-10 lg:py-12 space-y-12">
        {/* Section 1: Overview & KPI Strip */}
        <section id="overview" className="space-y-8">
          <div className="space-y-3 max-w-4xl">
            <p className="text-sm text-slate-500">
              Paper-Trading Research Verification
              <span aria-hidden="true"> · </span>
              Initial Market: BTC/USDT
              <span aria-hidden="true"> · </span>
              Public Market Data Only
              <span aria-hidden="true"> · </span>
              No Live Orders
            </p>
            <h1 className="font-display text-3xl lg:text-4xl font-bold tracking-tight text-slate-900 [text-wrap:balance]">
              Controlled Remediation from Audited RC2 Baseline to Hardened Release Candidate 3
            </h1>
            <p className="text-base leading-relaxed text-slate-600 max-w-3xl">
              Independent forensic review classified RC2 as blocked due to double exit accounting, IEEE 754 NaN propagation into drawdown locks, fail-open safety gates, non-atomic persistence, stale candle cropping, and API input gaps. RC3 resolves findings QX-01 through QX-25 across six verification batches while leaving the pristine RC2 baseline untouched.
            </p>
          </div>

          {/* 4-Column KPI Strip */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
            <div className="rounded-xl border border-slate-200 bg-white p-5 space-y-1.5">
              <div className="text-sm font-medium text-slate-500">Audit Defects Remediated</div>
              <div className="font-mono text-2xl font-semibold text-slate-900 tabular-nums">
                25 / 25
              </div>
              <div className="text-xs text-slate-600">
                QX-01 through QX-25 fixed · 8 / 8 legacy D1–D8 closed
              </div>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-5 space-y-1.5">
              <div className="text-sm font-medium text-slate-500">Regression Test Suites</div>
              <div className="font-mono text-2xl font-semibold text-emerald-700 tabular-nums">
                22 / 22 PASS
              </div>
              <div className="text-xs text-slate-600">
                21 existing suites preserved · +1 comprehensive RC3 suite
              </div>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-5 space-y-1.5">
              <div className="text-sm font-medium text-slate-500">50-Cycle Runtime Soak</div>
              <div className="font-mono text-2xl font-semibold text-slate-900 tabular-nums">
                1.69 s
              </div>
              <div className="text-xs text-slate-600">
                33.8 ms/cycle · RSS +0.4 MB · Threads 3 to 3
              </div>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-5 space-y-1.5">
              <div className="text-sm font-medium text-slate-500">Kraken Public Data Probe</div>
              <div className="font-mono text-2xl font-semibold text-emerald-700 tabular-nums">
                1,432 Markets
              </div>
              <div className="text-xs text-slate-600">
                BTC/USDT read-only · 7/7 timeframes live · 0 orders placed
              </div>
            </div>
          </div>
        </section>

        {/* Section 2: Interactive Defect & Remediation Ledger */}
        <section id="defects" className="space-y-5">
          <div className="flex flex-col lg:flex-row lg:items-end lg:justify-between gap-4">
            <div className="space-y-1">
              <h2 className="font-display text-xl font-semibold text-slate-900">
                Forensic Defect &amp; Remediation Ledger (QX-01 to QX-25)
              </h2>
              <p className="text-sm text-slate-600">
                Click any row to inspect root cause, exact file and symbol repair, safety invariant, and verifying script.
              </p>
            </div>

            <div className="text-sm text-slate-600 font-mono tabular-nums">
              Showing {filteredDefects.length} of {DEFECT_REGISTER.length} findings
            </div>
          </div>

          {/* Filter Toolbar */}
          <div className="rounded-xl border border-slate-200 bg-white p-4 space-y-4">
            <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
              <div className="relative flex-1 max-w-md">
                <Search
                  className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400"
                  aria-hidden="true"
                />
                <input
                  type="text"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Filter by ID, function, filename, or defect..."
                  aria-label="Search defect ledger"
                  className="w-full rounded-lg border border-slate-200 bg-slate-50 py-2 pl-9 pr-3 text-sm text-slate-900 placeholder:text-slate-400 focus:border-slate-400 focus:bg-white focus:outline-none"
                />
              </div>

              <div className="flex flex-wrap items-center gap-1 rounded-lg bg-slate-100 p-1">
                {SEVERITY_OPTIONS.map((sev) => {
                  const active = severityFilter === sev;
                  const countLabel =
                    sev === 'All' ? DEFECT_REGISTER.length : severityCounts[sev];
                  return (
                    <button
                      key={sev}
                      type="button"
                      onClick={() => setSeverityFilter(sev)}
                      className={`rounded-md px-3 py-1.5 text-xs font-medium transition-colors whitespace-nowrap shrink-0 cursor-pointer ${
                        active
                          ? 'bg-white text-slate-900 shadow-xs'
                          : 'text-slate-600 hover:text-slate-900'
                      }`}
                    >
                      {sev} ({countLabel})
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-1.5 border-t border-slate-100 pt-3">
              {BATCH_OPTIONS.map((batch) => {
                const active = batchFilter === batch;
                return (
                  <button
                    key={batch}
                    type="button"
                    onClick={() => setBatchFilter(batch)}
                    className={`rounded-md px-2.5 py-1.5 text-xs font-medium transition-colors whitespace-nowrap shrink-0 cursor-pointer ${
                      active
                        ? 'bg-slate-900 text-white'
                        : 'bg-slate-100 text-slate-600 hover:bg-slate-200 hover:text-slate-900'
                    }`}
                  >
                    {batch}
                  </button>
                );
              })}
            </div>
          </div>

          {/* High-Density Defect Table */}
          <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
            {filteredDefects.length === 0 ? (
              <div className="p-10 text-center space-y-3">
                <p className="text-sm font-medium text-slate-900">
                  No forensic findings match the current filter criteria.
                </p>
                <p className="text-sm text-slate-500">
                  Adjust your severity, batch, or search query to inspect repaired findings.
                </p>
                <button
                  type="button"
                  onClick={resetFilters}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-4 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer"
                >
                  <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Reset Filters</span>
                </button>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-left text-sm">
                  <thead>
                    <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold text-slate-600">
                      <th className="py-3 pl-4 pr-2 w-24">ID</th>
                      <th className="py-3 px-3 w-24">Severity</th>
                      <th className="py-3 px-3">Finding Summary</th>
                      <th className="py-3 px-3">Target Module</th>
                      <th className="py-3 pl-3 pr-4 text-right w-36">RC3 Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {filteredDefects.map((defect) => {
                      const isExpanded = expandedId === defect.id;
                      return (
                        <DefectTableRow
                          key={defect.id}
                          defect={defect}
                          isExpanded={isExpanded}
                          onToggle={() => setExpandedId(isExpanded ? '' : defect.id)}
                        />
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </section>

        {/* Section 3: Verification Matrix */}
        <section id="verification" className="space-y-5">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div className="space-y-1">
              <h2 className="font-display text-xl font-semibold text-slate-900">
                Executed Verification &amp; Forensic Evidence Matrix
              </h2>
              <p className="text-sm text-slate-600">
                Executed on Python 3.10.12 Linux runtime after all RC3 code edits. Unmodified probes run verbatim.
              </p>
            </div>

            <div className="flex items-center gap-1 rounded-lg bg-slate-200/70 p-1 self-start sm:self-auto">
              <button
                type="button"
                onClick={() => setVerificationTab('regression')}
                className={`rounded-md px-3.5 py-1.5 text-xs font-medium transition-colors whitespace-nowrap shrink-0 cursor-pointer ${
                  verificationTab === 'regression'
                    ? 'bg-white text-slate-900 shadow-xs'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                Regression Suites ({REGRESSION_SUITES.length})
              </button>
              <button
                type="button"
                onClick={() => setVerificationTab('forensic')}
                className={`rounded-md px-3.5 py-1.5 text-xs font-medium transition-colors whitespace-nowrap shrink-0 cursor-pointer ${
                  verificationTab === 'forensic'
                    ? 'bg-white text-slate-900 shadow-xs'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                Probes, Soak &amp; Connectivity ({FORENSIC_PROBES.length})
              </button>
            </div>
          </div>

          <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
            {verificationTab === 'regression' ? (
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-left text-sm">
                  <thead>
                    <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold text-slate-600">
                      <th className="py-3 pl-5 pr-3">Test Script</th>
                      <th className="py-3 px-3">Subsystem Coverage</th>
                      <th className="py-3 pl-3 pr-5 text-right">Executed Outcome</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {REGRESSION_SUITES.map((suite) => (
                      <tr key={suite.name} className="hover:bg-slate-50/70">
                        <td className="py-2.5 pl-5 pr-3 font-mono text-xs font-medium text-slate-900">
                          tests/{suite.name}
                        </td>
                        <td className="py-2.5 px-3 text-slate-600">{suite.category}</td>
                        <td className="py-2.5 pl-3 pr-5 text-right font-mono text-xs font-semibold text-emerald-700">
                          {suite.outcome}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-left text-sm">
                  <thead>
                    <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold text-slate-600">
                      <th className="py-3 pl-5 pr-3">Script</th>
                      <th className="py-3 px-3">Audit Scope</th>
                      <th className="py-3 px-3">Observed Measurement &amp; Notes</th>
                      <th className="py-3 pl-3 pr-5 text-right">Exit Code</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {FORENSIC_PROBES.map((probe) => (
                      <tr key={probe.name} className="hover:bg-slate-50/70">
                        <td className="py-2.5 pl-5 pr-3 font-mono text-xs font-medium text-slate-900 whitespace-nowrap">
                          {probe.name}
                        </td>
                        <td className="py-2.5 px-3 text-xs text-slate-600 whitespace-nowrap">
                          {probe.scope}
                        </td>
                        <td className="py-2.5 px-3 text-xs text-slate-700">{probe.summary}</td>
                        <td
                          className={`py-2.5 pl-3 pr-5 text-right font-mono text-xs font-semibold whitespace-nowrap ${
                            probe.exitCode === 0 ? 'text-emerald-700' : 'text-amber-700'
                          }`}
                        >
                          EXIT={probe.exitCode}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </section>

        {/* Section 4: Safety Boundaries & Legacy Reconciliation */}
        <section id="safety" className="grid grid-cols-1 lg:grid-cols-2 gap-8">
          <div className="space-y-4">
            <h2 className="font-display text-xl font-semibold text-slate-900">
              Paper-Only Execution &amp; Ledger Boundaries
            </h2>
            <div className="rounded-xl border border-slate-200 bg-white divide-y divide-slate-100">
              {SAFETY_BOUNDARIES.map((item) => (
                <div key={item.surface} className="p-4 space-y-1.5">
                  <div className="flex items-baseline justify-between gap-4">
                    <h3 className="text-sm font-semibold text-slate-900">{item.surface}</h3>
                    <span className="text-xs font-medium text-emerald-700 whitespace-nowrap">
                      {item.enforcement}
                    </span>
                  </div>
                  <p className="text-xs leading-relaxed text-slate-600">{item.mechanism}</p>
                  <p className="font-mono text-[11px] text-slate-500">
                    Verified by: {item.verifiedBy}
                  </p>
                </div>
              ))}
            </div>
          </div>

          <div className="space-y-4">
            <h2 className="font-display text-xl font-semibold text-slate-900">
              Legacy Audit Reconciliation (D1 to D8)
            </h2>
            <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
              <table className="w-full border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50 font-semibold text-slate-600">
                    <th className="py-3 pl-4 pr-2">ID</th>
                    <th className="py-3 px-2">Subsystem</th>
                    <th className="py-3 px-2">RC2 State</th>
                    <th className="py-3 pl-2 pr-4 text-right">RC3 Resolution</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {LEGACY_RECONCILIATION.map((row) => (
                    <tr key={row.id} className="hover:bg-slate-50/70">
                      <td className="py-3 pl-4 pr-2 font-mono font-semibold text-slate-900">
                        {row.id}
                      </td>
                      <td className="py-3 px-2">
                        <div className="font-medium text-slate-900">{row.subsystem}</div>
                        <div className="text-slate-500 mt-0.5">{row.issue}</div>
                      </td>
                      <td className="py-3 px-2 text-slate-600 whitespace-nowrap">
                        {row.rc2Status}
                      </td>
                      <td className="py-3 pl-2 pr-4 text-right">
                        <div className="font-medium text-emerald-700 whitespace-nowrap">
                          {row.rc3Status}
                        </div>
                        <div className="font-mono text-[11px] text-slate-500">
                          {row.linkedDefects.join(', ')}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </section>

        {/* Section 5: Disclosed Limitations & Release Artifacts */}
        <section id="artifacts" className="grid grid-cols-1 lg:grid-cols-2 gap-8">
          <div className="rounded-xl border border-slate-200 bg-white p-6 space-y-4">
            <h2 className="font-display text-lg font-semibold text-slate-900">
              Disclosed Limitations &amp; Environment Scope
            </h2>
            <ul className="space-y-3 text-sm leading-relaxed text-slate-600 list-disc pl-5">
              <li>
                <strong className="font-medium text-slate-900">Unmodified repro_engine.py QX-04 check:</strong>{' '}
                Lines 53–57 of the preserved forensic script test a synthetic local literal (`max(0.0, 1e-6)`) rather than calling `QuantexUltimate._execute`. Real zero/NaN size rejection is verified in `test_rc3_repairs.py`.
              </li>
              <li>
                <strong className="font-medium text-slate-900">Immutable probe static warnings:</strong>{' '}
                `stage_v_validation.py` flags 3 unused local variables in unmodified `repro_nan_gates.py` and `soak.py`. All production runtime modules and all 22 regression test scripts pass `pyflakes` with zero non-cosmetic warnings.
              </li>
              <li>
                <strong className="font-medium text-slate-900">Python 3.10 Linux vs Python 3.12 Windows:</strong>{' '}
                Verification executed on Python 3.10.12 Linux without `yfinance` installed; `CrossAssetIntelligence` degrades gracefully. Windows `.bat`/`.ps1` installers remain untested on a physical Windows host.
              </li>
              <li>
                <strong className="font-medium text-slate-900">No profitability claim:</strong>{' '}
                Engineering repairs establish numerical safety, accounting integrity, and fail-closed controls; multi-hundred-trade out-of-sample evidence is required before drawing strategy edge conclusions.
              </li>
            </ul>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-6 space-y-4">
            <h2 className="font-display text-lg font-semibold text-slate-900">
              Release Package &amp; Checksum Provenance
            </h2>
            <div className="space-y-3 text-sm">
              <div>
                <div className="text-xs font-medium text-slate-500">
                  Pristine RC2 Tree SHA-256 ({RELEASE_ARTIFACTS.rc2PristineFileCount} files unchanged)
                </div>
                <div className="mt-1 font-mono text-xs text-slate-900 break-all">
                  {RELEASE_ARTIFACTS.rc2PristineTreeSha256}
                </div>
              </div>

              <div>
                <div className="text-xs font-medium text-slate-500">
                  RC3 Release Archive &amp; Verification File ({RELEASE_ARTIFACTS.archiveFileCount} packaged files)
                </div>
                <div className="mt-1 font-mono text-xs text-slate-800">
                  {RELEASE_ARTIFACTS.archiveName} · {RELEASE_ARTIFACTS.checksumFile}
                </div>
                <div className="mt-1 font-mono text-xs text-slate-900 break-all">
                  {RELEASE_ARTIFACTS.archiveSha256}
                </div>
              </div>

              <div className="border-t border-slate-100 pt-3">
                <div className="text-xs font-medium text-slate-500 mb-2">
                  Generated RC3 Engineering Documentation ({RELEASE_ARTIFACTS.reports.length} deliverables)
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5 font-mono text-xs text-slate-700">
                  {RELEASE_ARTIFACTS.reports.map((doc) => (
                    <div key={doc} className="truncate" title={doc}>
                      {doc}
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </section>
      </main>

      <footer className="border-t border-slate-200 bg-white">
        <div className="mx-auto flex flex-col sm:flex-row sm:items-center justify-between gap-2 max-w-[1360px] px-6 py-5 lg:px-10 text-xs text-slate-500">
          <span>QUANTEX RC3 Quantitative Research &amp; Repair Audit System</span>
          <span>Paper-Trading Research Only · BTC/USDT Baseline · Public Market Data Only</span>
        </div>
      </footer>
    </div>
  );
}

interface DefectTableRowProps {
  defect: (typeof DEFECT_REGISTER)[number];
  isExpanded: boolean;
  onToggle: () => void;
}

function DefectTableRow({ defect, isExpanded, onToggle }: DefectTableRowProps) {
  return (
    <>
      <tr
        onClick={onToggle}
        className={`cursor-pointer transition-colors ${
          isExpanded ? 'bg-slate-50' : 'hover:bg-slate-50/70'
        }`}
      >
        <td className="py-3 pl-4 pr-2 font-mono text-xs font-semibold text-slate-900 whitespace-nowrap">
          <span className="inline-flex items-center gap-1.5">
            {isExpanded ? (
              <ChevronDown className="h-3.5 w-3.5 text-slate-500" aria-hidden="true" />
            ) : (
              <ChevronRight className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
            )}
            <span>{defect.id}</span>
          </span>
        </td>
        <td className={`py-3 px-3 text-xs whitespace-nowrap ${severityTextColor(defect.severity)}`}>
          {defect.severity}
        </td>
        <td className="py-3 px-3">
          <div className="font-medium text-slate-900">{defect.title}</div>
          <div className="text-xs text-slate-500 mt-0.5">{defect.batch}</div>
        </td>
        <td className="py-3 px-3 font-mono text-xs text-slate-600">{defect.targetFile}</td>
        <td className="py-3 pl-3 pr-4 text-right text-xs font-medium text-emerald-700 whitespace-nowrap">
          {defect.status}
        </td>
      </tr>
      {isExpanded && (
        <tr className="bg-slate-50/80">
          <td colSpan={5} className="px-6 py-4 border-t border-slate-100">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
              <div className="space-y-1">
                <div className="font-semibold text-slate-700">Target Function &amp; Root Cause</div>
                <div className="font-mono text-[11px] text-slate-500">{defect.targetSymbol}</div>
                <p className="leading-relaxed text-slate-600">{defect.rootCause}</p>
              </div>
              <div className="space-y-1">
                <div className="font-semibold text-slate-700">Applied RC3 Repair &amp; Invariant</div>
                <p className="leading-relaxed text-slate-700">{defect.rc3Repair}</p>
                <p className="leading-relaxed text-slate-600 pt-1">
                  <span className="font-medium text-slate-800">Invariant:</span> {defect.invariant}
                </p>
                <p className="font-mono text-[11px] text-slate-500 pt-0.5">
                  Verified: {defect.verificationTarget}
                </p>
              </div>
            </div>
          </td>
        </tr>
      )}
    </>
  );
}
