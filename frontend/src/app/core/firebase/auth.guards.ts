import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { map } from 'rxjs';
import { FirebaseService } from './firebase.service';
import { hasPageAccess, roleHome } from './roles';

export const requireRole: CanActivateFn = (route) => {
  const router = inject(Router);
  const path = route.routeConfig?.path ?? '';
  return inject(FirebaseService).settledSession.pipe(map((session) => {
    if (session.status !== 'authenticated') return router.parseUrl('/login');
    return path === '**' || hasPageAccess(session.role, path) || router.parseUrl(roleHome(session.role));
  }));
};

export const loginOnly: CanActivateFn = () => {
  const router = inject(Router);
  return inject(FirebaseService).settledSession.pipe(map((session) =>
    session.status === 'authenticated' ? router.parseUrl(roleHome(session.role)) : true,
  ));
};
