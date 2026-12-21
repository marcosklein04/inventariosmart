// @ts-check
import eslint from '@eslint/js';
import tseslint from 'typescript-eslint';

export default tseslint.config(
  {
    ignores: [
      '**/node_modules/**',
      '**/dist/**',
      '**/build/**',
      '**/coverage/**',
      'apps/mobile/**',
      // Taller de animaciones (ADR 0025): Remotion trae su propio lint (npm run lint) y lo generado no se lintea.
      'herramientas/visuales/remotion/**',
      'herramientas/visuales/out/**',
      'herramientas/visuales/hyperframes/vendor/**',
      'packages/api-client/src/generated/**',
      '**/*.config.js',
      '**/*.config.cjs',
    ],
  },
  eslint.configs.recommended,
  ...tseslint.configs.recommended,
  {
    rules: {
      '@typescript-eslint/no-unused-vars': [
        'error',
        { argsIgnorePattern: '^_', varsIgnorePattern: '^_' },
      ],
      '@typescript-eslint/consistent-type-imports': 'error',
    },
  },
);
