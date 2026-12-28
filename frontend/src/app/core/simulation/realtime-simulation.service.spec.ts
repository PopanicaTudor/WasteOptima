import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import type { User } from 'firebase/auth';
import { onValue, ref } from 'firebase/database';
import { FIREBASE_INSTANCES } from '../firebase/firebase.providers';
import { FirebaseService, FirebaseSession } from '../firebase/firebase.service';
import { runId, wireProjection } from './realtime-fixture.spec-data';
import { RealtimeSimulation } from './realtime-simulation.service';

vi.mock('firebase/database', () => ({ ref: vi.fn(), onValue: vi.fn() }));

describe('RealtimeSimulation', () => {
  const sessionState = signal<FirebaseSession>({ status: 'unauthenticated' });
  const user = { uid: 'operator' } as User;
  let service: RealtimeSimulation;

  beforeEach(() => {
    vi.resetAllMocks();
    sessionState.set({ status: 'authenticated', role: 'operator', user });
    TestBed.configureTestingModule({ providers: [
      { provide: FirebaseService, useValue: { sessionState, connectionState: signal('connected') } },
      { provide: FIREBASE_INSTANCES, useValue: Promise.resolve({ database: {} }) },
    ] });
    service = TestBed.inject(RealtimeSimulation);
  });

  it('subscribes only to the selected run and stops delivering snapshots after abort or auth loss', async () => {
    const unsubscribe = vi.fn();
    vi.mocked(onValue).mockReturnValue(unsubscribe);
    const request = new AbortController();
    const receive = vi.fn();
    service.observe(runId, request.signal, receive);
    await vi.waitFor(() => expect(onValue).toHaveBeenCalledOnce());
    expect(ref).toHaveBeenCalledExactlyOnceWith(expect.anything(), `runs/${runId}`);
    const callback = vi.mocked(onValue).mock.calls[0][1];
    const snapshot = (value: unknown) => ({ val: () => value }) as Parameters<typeof callback>[0];
    callback(snapshot(null));
    callback(snapshot(wireProjection()));
    callback(snapshot({ schema_version: 2 }));
    expect(receive.mock.calls.map(([event]) => event.kind)).toEqual(['missing', 'value', 'invalid']);
    sessionState.set({ status: 'unauthenticated' });
    callback(snapshot(wireProjection()));
    request.abort();
    expect(unsubscribe).toHaveBeenCalledOnce();
    expect(receive).toHaveBeenCalledTimes(3);
  });

  it('declines unauthorized or aborted observers before accessing the SDK', async () => {
    service.observe(runId, AbortSignal.abort(), vi.fn());
    sessionState.set({ status: 'authenticated', role: 'administrator', user });
    service.observe(runId, new AbortController().signal, vi.fn());
    await Promise.resolve();
    expect(onValue).not.toHaveBeenCalled();
  });
});
