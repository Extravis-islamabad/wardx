import type { FieldKind } from '@/services/inventory-services';

export const FIELD_KINDS: { value: FieldKind; label: string }[] = [
  { value: 'text', label: 'Text' },
  { value: 'notes', label: 'Notes' },
  { value: 'url', label: 'Web address' },
  { value: 'number', label: 'Number' },
  { value: 'choice', label: 'Choice' },
];

export const canBeSecret = (kind: FieldKind) => kind === 'text' || kind === 'notes';
