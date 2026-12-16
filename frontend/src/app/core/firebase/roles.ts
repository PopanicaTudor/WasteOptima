export const ROLE_LABELS = {
  operator: 'Operator de salubritate',
  analyst: 'Analist urban',
  administrator: 'Administrator',
} as const;

export type Role = keyof typeof ROLE_LABELS;

const ROLE_PATHS: Record<Role, readonly string[]> = {
  operator: ['dashboard', 'history'],
  analyst: ['urban-analysis', 'simulations', 'history'],
  administrator: ['administration'],
};

export function isRole(value: unknown): value is Role {
  return typeof value === 'string' && Object.hasOwn(ROLE_LABELS, value);
}

export function roleHome(role: Role): string {
  return '/' + ROLE_PATHS[role][0];
}

export function hasPageAccess(role: Role, path: string): boolean {
  return ROLE_PATHS[role].includes(path);
}
