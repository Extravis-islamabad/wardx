import { Input, Select, Switch } from 'antd';
import { useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { Box, Button, FormField, PageLoader, PageShell } from '@/components';
import { ROUTES } from '@/constants/enums/routes';
import { ReportFilters, ReportPreviewTable } from '@/features/reports/components';
import {
  useCustomReports,
  useDatasets,
  useExportReport,
  usePreviewReport,
  useSaveCustomReport,
} from '@/features/reports/hooks';
import {
  COUNT,
  NEW_REPORT,
  STARTERS,
  emptyDefinition,
  localZone,
  problemOf,
} from '@/features/reports/schemas/customReports';
import { buildPath } from '@/features/reports/schemas/reportPaths';
import type { ReportDefinition } from '@/services/reports-services';
import { notify } from '@/utils/notify';

const NO_SORT = '';

/** Puts a report together: what it is about, its columns and conditions, with a look at the rows. */
export default function ReportBuilder() {
  const { reportId = NEW_REPORT } = useParams();
  const navigate = useNavigate();
  const datasets = useDatasets();
  const reports = useCustomReports();
  const saved = reports.data?.find((r) => r.id === reportId);
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [definition, setDefinition] = useState<ReportDefinition | null>(null);
  const [loadedId, setLoadedId] = useState<string | null>(null);
  const { mutate: show, data: preview, isPending: isShowing, reset: clear } = usePreviewReport();
  const { mutateAsync: save, isPending: isSaving } = useSaveCustomReport();
  const { mutate: exportReport, isPending: isExporting } = useExportReport();

  // Once per report: a refetch must not undo what is being changed here.
  useEffect(() => {
    if (loadedId === reportId || !datasets.data) return;
    if (reportId === NEW_REPORT) {
      const first = datasets.data[0];
      if (!first) return;
      setName('');
      setDescription('');
      setDefinition(emptyDefinition(first));
      clear();
    } else {
      if (!saved) return;
      setName(saved.name);
      setDescription(saved.description ?? '');
      setDefinition(saved.definition);
      show(saved.definition);
    }
    setLoadedId(reportId);
  }, [clear, datasets.data, loadedId, reportId, saved, show]);

  const back = () => navigate(ROUTES.REPORTS);
  if (reportId !== NEW_REPORT && reports.isSuccess && !saved && loadedId !== reportId)
    return (
      <PageShell title="Report" description="This report is not there any more.">
        <Button variant="primary" onClick={back}>
          Back to reports
        </Button>
      </PageShell>
    );
  if (!definition) return <PageLoader />;

  const dataset = datasets.data?.find((d) => d.key === definition.dataset);
  const columns = dataset?.columns ?? [];
  const problem = problemOf(definition);
  const change = (next: Partial<ReportDefinition>) => {
    const d = { ...definition, ...next };
    const sortable = d.sort_by === COUNT ? d.count_alike : !!d.sort_by && d.columns.includes(d.sort_by);
    setDefinition(sortable ? d : { ...d, sort_by: null });
  };
  const start = (at: number) => {
    const from = STARTERS[at];
    if (!from) return;
    const next = { ...from.definition, time_zone: localZone() };
    setName(from.name);
    setDescription(from.description);
    setDefinition(next);
    show(next);
  };
  const onSave = async () => {
    try {
      const kept = await save({
        id: reportId === NEW_REPORT ? null : reportId,
        payload: { name: name.trim(), description: description.trim() || null, definition },
      });
      notify.success('Report saved');
      setLoadedId(kept.id);
      navigate(buildPath(kept.id), { replace: true });
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };
  const named = name.trim().length >= 2;

  return (
    <PageShell
      title={saved ? saved.name : 'New report'}
      description={dataset?.hint}
      actions={
        <>
          <Button variant="admin" onClick={back}>
            Close
          </Button>
          <Button
            variant="admin"
            disabled={!!problem}
            loading={isExporting}
            onClick={() => exportReport({ name: named ? name.trim() : 'report', definition })}
          >
            Download CSV
          </Button>
          <Button variant="primary" disabled={!!problem || !named} loading={isSaving} onClick={onSave}>
            Save report
          </Button>
        </>
      }
    >
      <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-[22rem_minmax(0,1fr)]">
        <Box className="px-3">
          {reportId === NEW_REPORT && (
            <FormField label="Start from" htmlFor="build-starter">
              <Select
                id="build-starter"
                className="w-full"
                placeholder="A ready-made report"
                value={null}
                onChange={(at) => at !== null && start(at)}
                options={STARTERS.flatMap((s, value) =>
                  datasets.data?.some((d) => d.key === s.definition.dataset)
                    ? [{ value, label: s.name, title: s.description }]
                    : [],
                )}
              />
            </FormField>
          )}
          <FormField label="Name" htmlFor="build-name" required>
            <Input id="build-name" value={name} maxLength={120} onChange={(e) => setName(e.target.value)} />
          </FormField>
          <FormField label="Description" htmlFor="build-description">
            <Input
              id="build-description"
              value={description}
              maxLength={500}
              onChange={(e) => setDescription(e.target.value)}
            />
          </FormField>
          <FormField label="About" htmlFor="build-dataset">
            <Select
              id="build-dataset"
              className="w-full"
              value={definition.dataset}
              options={datasets.data?.map((d) => ({ value: d.key, label: d.label }))}
              onChange={(key) => {
                const next = datasets.data?.find((d) => d.key === key);
                if (next) setDefinition(emptyDefinition(next));
              }}
            />
          </FormField>
          <FormField label="Columns" htmlFor="build-columns" hint="In the order you choose them.">
            <Select
              id="build-columns"
              mode="multiple"
              className="w-full"
              value={definition.columns}
              options={columns.map((c) => ({ value: c.key, label: c.label }))}
              showSearch={{ optionFilterProp: 'label' }}
              onChange={(chosen) => change({ columns: chosen })}
            />
          </FormField>
          <FormField label="Only rows where" htmlFor="build-filters">
            <ReportFilters columns={columns} filters={definition.filters} onChange={(filters) => change({ filters })} />
          </FormField>
          <FormField
            label="Count rows that are alike"
            htmlFor="build-count"
            hint="One row for each combination of the columns, with how many there were."
          >
            <Switch
              id="build-count"
              checked={definition.count_alike}
              onChange={(count_alike) => change({ count_alike })}
            />
          </FormField>
          <div className="grid grid-cols-2 gap-x-3">
            <FormField label="Sort by" htmlFor="build-sort">
              <Select
                id="build-sort"
                className="w-full"
                value={definition.sort_by ?? NO_SORT}
                onChange={(key) => change({ sort_by: key || null })}
                options={[
                  { value: NO_SORT, label: definition.count_alike ? 'Most first' : 'As it comes' },
                  ...(definition.count_alike ? [{ value: COUNT, label: 'Count' }] : []),
                  ...columns
                    .filter((c) => definition.columns.includes(c.key))
                    .map((c) => ({ value: c.key, label: c.label })),
                ]}
              />
            </FormField>
            <FormField label="Largest first" htmlFor="build-descending">
              <Switch
                id="build-descending"
                disabled={!definition.sort_by}
                checked={definition.descending}
                onChange={(descending) => change({ descending })}
              />
            </FormField>
          </div>
          {problem && <p className="mb-2 text-xs opacity-65">{problem}</p>}
          <Button
            variant="primary"
            className="w-full"
            disabled={!!problem}
            loading={isShowing}
            onClick={() => show(definition)}
          >
            Show
          </Button>
        </Box>
        <ReportPreviewTable preview={preview} loading={isShowing} />
      </div>
    </PageShell>
  );
}
