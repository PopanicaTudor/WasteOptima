import { inject, Injectable } from '@angular/core';
import { FIREBASE_INSTANCES } from '../firebase/firebase.providers';
import { FirebaseService } from '../firebase/firebase.service';
import { isRunUuid, parseProjection, RealtimeProjection } from './realtime-projection';

export type ProjectionEvent = { kind: 'value'; projection: RealtimeProjection }
  | { kind: 'missing' | 'invalid' | 'unavailable' | 'denied' };

@Injectable({ providedIn: 'root' })
export class RealtimeSimulation {
  private readonly instances = inject(FIREBASE_INSTANCES, { optional: true });
  private readonly firebase = inject(FirebaseService);
  readonly connection = this.firebase.connectionState;

  observe(runId: string, signal: AbortSignal, receive: (event: ProjectionEvent) => void): void {
    const session = this.firebase.sessionState();
    if (session.status !== 'authenticated' || (session.role !== 'operator' && session.role !== 'analyst')) return;
    const active = () => {
      const current = this.firebase.sessionState();
      return !signal.aborted && current.status === 'authenticated' && current.user === session.user && current.role === session.role;
    };
    if (!active()) return;
    if (!this.instances || !isRunUuid(runId)) {
      receive({ kind: 'unavailable' });
      return;
    }
    const instances = this.instances;
    void Promise.all([instances, import('firebase/database')]).then(([{ database }, { onValue, ref }]) => {
      if (!active()) return;
      const unsubscribe = onValue(ref(database, `runs/${runId}`), (snapshot) => {
        if (!active()) return;
        let projection: RealtimeProjection | null;
        try {
          projection = parseProjection(snapshot.val(), runId);
        } catch {
          receive({ kind: 'invalid' });
          return;
        }
        receive(projection ? { kind: 'value', projection } : { kind: 'missing' });
      }, (error) => {
        const code = 'code' in error ? String(error.code) : error.message;
        if (active()) receive({ kind: /permission[_ -]denied/i.test(code) ? 'denied' : 'unavailable' });
      });
      if (signal.aborted) unsubscribe();
      else signal.addEventListener('abort', unsubscribe, { once: true });
    }).catch(() => {
      if (active()) receive({ kind: 'unavailable' });
    });
  }
}
