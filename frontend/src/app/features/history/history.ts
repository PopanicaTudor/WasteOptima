import { ChangeDetectionStrategy, Component, computed, DestroyRef, effect, inject, signal, untracked } from '@angular/core';
import { SimulationApi } from '../../core/simulation/simulation-api.service';
import { formatRunTime, formatUnits, runLabel } from '../../core/simulation/simulation-display';
import {
  CollectionOperation, FRACTION_LABELS, FRACTION_OPTIONS, FractionFilter,
  OPERATION_STATUS_LABELS, OperationStatus, SimulationRun,
} from '../../core/simulation/simulation.models';
import { EmptyState } from '../../shared/components/empty-state/empty-state';
import { PageHeader } from '../../shared/components/page-header/page-header';

type LoadingState = 'loading' | 'ready' | 'error';

@Component({
  imports: [PageHeader, EmptyState],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <app-page-header title="Istoric"
      description="Evidența operațiunilor de colectare finalizate." />

    <section class="surface" aria-labelledby="collection-history">
      <h2 class="panel-heading" id="collection-history">Operațiuni de colectare</h2>
      @if (authorization()) {
        <div class="history-controls">
          <label>Simulare
            <select #runSelect (change)="selectRun(runSelect.value)" [disabled]="runsState() !== 'ready' || !runs().length">
              @if (!runs().length) { <option value="">Nicio simulare selectată</option> }
              @for (run of runs(); track run.run_id) {
                <option [value]="run.run_id" [selected]="run.run_id === selectedRunId()">{{ runLabel(run) }}</option>
              }
            </select>
          </label>
          <label>Fracție
            <select #fractionSelect (change)="selectFraction(fractionSelect.value)">
              @for (fraction of fractions; track fraction) {
                <option [value]="fraction" [selected]="fraction === selectedFraction()">
                  {{ fraction === 'all' ? 'Toate fracțiile' : fractionLabels[fraction] }}
                </option>
              }
            </select>
          </label>
          <label>Stare
            <select #statusSelect (change)="selectStatus(statusSelect.value)">
              <option value="all" [selected]="selectedStatus() === 'all'">Toate stările</option>
              @for (status of statuses; track status) {
                <option [value]="status" [selected]="status === selectedStatus()">{{ statusLabels[status] }}</option>
              }
            </select>
          </label>
          <button type="button" (click)="refresh()" [disabled]="runsState() === 'loading'">Actualizează</button>
        </div>

        @if (runsState() === 'loading') {
          <p class="history-message" role="status">Se încarcă simulările…</p>
        } @else if (runsState() === 'error') {
          <p class="history-message" role="alert">Lista simulărilor nu s-a putut încărca. Încearcă din nou.</p>
        } @else if (!selectedRunId()) {
          <app-empty-state icon="history" title="Nu există simulări disponibile"
                           description="Istoricul este asociat unei rulări de simulare." />
        } @else if (operationsState() === 'loading') {
          <p class="history-message" role="status">Se încarcă istoricul operațiunilor…</p>
        } @else if (operationsState() === 'error') {
          <p class="history-message" role="alert">Istoricul nu s-a putut încărca. Încearcă din nou.</p>
        } @else if (!operations().length) {
          <app-empty-state icon="history" title="Simularea nu are operațiuni finalizate"
                           description="Aici apar încercările reușite, eșuate și anulate." />
        } @else if (!filtered().length) {
          <app-empty-state icon="history" title="Nicio operațiune pentru filtrele selectate"
                           description="Alege o altă fracție sau stare." />
        } @else {
          <div class="table-scroll" tabindex="0" role="region" aria-label="Tabelul operațiunilor finalizate">
            <table>
              <caption class="visually-hidden">Istoric, în ordinea descrescătoare a orei de finalizare</caption>
              <thead>
                <tr>
                  <th scope="col">Fracție</th><th scope="col">Vehicul</th><th scope="col">Locație</th>
                  <th scope="col">Volum colectat</th><th scope="col">Început simulat</th>
                  <th scope="col">Final simulat</th><th scope="col">Stare</th><th scope="col">Cod eroare</th>
                </tr>
              </thead>
              <tbody>
                @for (operation of filtered(); track operation.operation_id) {
                  <tr>
                    <td>{{ fractionLabels[operation.fraction_code] }}</td>
                    <td>{{ operation.vehicle_logical_key }}</td>
                    <td>
                      {{ locationLabel(operation) }}
                      @if (operation.reference_platform_id !== null) {
                        <small>Platformă #{{ operation.reference_platform_id }}</small>
                      }
                    </td>
                    <td>{{ formatVolume(operation.actual_volume_ml) }}</td>
                    <td>
                      @if (operation.started_sim_at; as startedAt) {
                        <time [attr.datetime]="startedAt">{{ formatRunTime(startedAt) }}</time>
                      } @else { Indisponibil }
                    </td>
                    <td><time [attr.datetime]="operation.finished_sim_at">{{ formatRunTime(operation.finished_sim_at) }}</time></td>
                    <td><span class="operation-status" [attr.data-status]="operation.status">{{ statusLabels[operation.status] }}</span></td>
                    <td>{{ operation.failure_code ?? '—' }}</td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        }
      } @else {
        <p class="history-message" role="status">Istoricul este disponibil pentru operatori și analiști autentificați.</p>
      }
    </section>
  `,
  styleUrl: './history.scss',
})
export class History {
  private readonly api = inject(SimulationApi);
  private request?: AbortController;
  protected readonly authorization = this.api.authorization;
  protected readonly runs = signal<SimulationRun[]>([]);
  protected readonly selectedRunId = signal('');
  protected readonly runsState = signal<LoadingState>('loading');
  protected readonly operationsState = signal<LoadingState>('loading');
  protected readonly operations = signal<CollectionOperation[]>([]);
  protected readonly selectedFraction = signal<FractionFilter>('all');
  protected readonly selectedStatus = signal<OperationStatus | 'all'>('all');
  protected readonly fractions = FRACTION_OPTIONS;
  protected readonly fractionLabels = FRACTION_LABELS;
  protected readonly statuses = Object.keys(OPERATION_STATUS_LABELS) as OperationStatus[];
  protected readonly statusLabels = OPERATION_STATUS_LABELS;
  protected readonly runLabel = runLabel;
  protected readonly formatRunTime = formatRunTime;
  protected readonly filtered = computed(() => {
    const fraction = this.selectedFraction();
    const status = this.selectedStatus();
    return this.operations().filter((operation) =>
      (fraction === 'all' || operation.fraction_code === fraction) && (status === 'all' || operation.status === status));
  });

  constructor() {
    inject(DestroyRef).onDestroy(() => this.request?.abort());
    effect(() => {
      const authorization = this.authorization();
      this.request?.abort();
      this.runs.set([]);
      this.selectedRunId.set('');
      this.operations.set([]);
      if (authorization) untracked(() => void this.refresh());
    });
  }

  protected async refresh(): Promise<void> {
    const request = this.beginRequest();
    const signal = AbortSignal.any([request, AbortSignal.timeout(10_000)]);
    this.runsState.set('loading');
    try {
      const runs = await this.api.runs(signal);
      signal.throwIfAborted();
      const selected = runs.find((run) => run.run_id === this.selectedRunId()) ?? runs[0];
      this.runs.set(runs);
      this.selectedRunId.set(selected?.run_id ?? '');
      this.runsState.set('ready');
      if (selected) await this.loadOperations(selected.run_id, request);
    } catch {
      if (!request.aborted) this.runsState.set('error');
    }
  }

  protected selectRun(id: string): void {
    if (id === this.selectedRunId() || !this.runs().some((run) => run.run_id === id)) return;
    this.selectedRunId.set(id);
    void this.loadOperations(id, this.beginRequest());
  }

  protected selectFraction(value: string): void {
    const fraction = this.fractions.find((option) => option === value);
    if (fraction) this.selectedFraction.set(fraction);
  }

  protected selectStatus(value: string): void {
    const status = this.statuses.find((option) => option === value);
    if (status || value === 'all') this.selectedStatus.set(status ?? 'all');
  }

  protected formatVolume(value: string | null): string {
    return formatUnits(value === null ? null : BigInt(value), 3, 'L');
  }

  protected locationLabel(row: CollectionOperation): string {
    return row.platform_label || row.platform_logical_key || row.disposal_point_name || 'Indisponibil';
  }

  private beginRequest(): AbortSignal {
    this.request?.abort();
    this.request = new AbortController();
    this.operations.set([]);
    this.operationsState.set('loading');
    return this.request.signal;
  }

  private async loadOperations(runId: string, request: AbortSignal): Promise<void> {
    const signal = AbortSignal.any([request, AbortSignal.timeout(10_000)]);
    try {
      const rows = await this.api.operations(runId, signal);
      signal.throwIfAborted();
      this.operations.set(rows);
      this.operationsState.set('ready');
    } catch {
      if (!request.aborted) this.operationsState.set('error');
    }
  }
}
