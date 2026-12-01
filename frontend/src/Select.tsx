import { Children, isValidElement } from 'react'
import type { ReactNode } from 'react'
import SearchCombobox from './SearchCombobox'

/** A styled select with the same bounded, keyboard-accessible menu as record lookups. */
export default function Select({ label, value, onChange, children, disabled, required }: {
  label: string; value: string; onChange: (value: string) => void; children: ReactNode; disabled?: boolean; required?: boolean
}) {
  const options = Children.toArray(children).filter(isValidElement<{ value: string; children: ReactNode; disabled?: boolean }>).map((child) => ({
    value: child.props.value, label: String(child.props.children), disabled: child.props.disabled,
  }))
  return <SearchCombobox selectOnly label={label} value={value} onChange={onChange} options={options} disabled={disabled} required={required} />
}
