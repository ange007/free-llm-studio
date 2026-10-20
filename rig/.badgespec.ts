/**
 * Tests for the multilang badge helpers — `isMultiLangInput` and `languageOf`.
 *
 * The badge is the only sign a field carries languages once a form uses one switch for all of them, so what
 * it must never do is claim a field is translated when it is not. Calls the composable directly (no SFC
 * mount) so it runs under both the Vue 2 and the Vue 3 runner, like the specs beside it.
 */
import { describe, it, expect, beforeEach } from 'vitest'
import { useEditFormInputs, resetGlobalEditFormInputs } from '../../../../src/composables/useEditFormInputs'

beforeEach(() => {
  resetGlobalEditFormInputs()
})

function api() {
  return useEditFormInputs({ initialData: {}, initialSchema: [] })
}

function input(schema: Record<string, any>, key = 'title') {
  return { schema: { key, ...schema }, getKey: () => key }
}

describe('isMultiLangInput', () => {
  it('is true for the shape the backend sends: options.multi_lang', () => {
    // PHP writes `setOption('multi_lang', true)`, which arrives under options in snake_case.
    expect(api().isMultiLangInput(input({ options: { multi_lang: true } }))).toBe(true)
  })

  it('is true for the camelCase shape a schema may declare directly', () => {
    expect(api().isMultiLangInput(input({ multiLang: true }))).toBe(true)
    expect(api().isMultiLangInput(input({ options: { multiLang: true } }))).toBe(true)
  })

  it('is false for a plain field', () => {
    expect(api().isMultiLangInput(input({ options: { placeholder: 'x' } }, 'identifier'))).toBe(false)
    expect(api().isMultiLangInput(input({}, 'price'))).toBe(false)
  })

  it('is false for anything that is not an input', () => {
    expect(api().isMultiLangInput(null)).toBe(false)
    expect(api().isMultiLangInput({})).toBe(false)
  })
})

describe('languageOf', () => {
  it('is the form language while a field has no override', () => {
    const form = api()
    form.currentLang.value = 'uk'
    expect(form.languageOf(input({ options: { multi_lang: true } }))).toBe('uk')
  })

  it('is the field override once one is set, and the rest of the form is unaffected', () => {
    const form = api()
    form.currentLang.value = 'uk'
    const title = input({ options: { multi_lang: true } }, 'title')
    const description = input({ options: { multi_lang: true } }, 'description')

    form.onInputLanguageChange('en', title)

    expect(form.languageOf(title)).toBe('en')
    expect(form.languageOf(description)).toBe('uk')
  })
})
