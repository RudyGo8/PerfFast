/*
 * @Author: weisheng
 * @Date: 2025-09-02 09:42:36
 * @LastEditTime: 2026-04-10 11:01:37
 * @LastEditors: weisheng
 * @Description:
 * @FilePath: /wot-starter/src/composables/types/theme.ts
 * 记得注释
 */
import type { ConfigProviderThemeVars } from '@wot-ui/ui'

export type PrimaryShadeKey
  = | 'primary1'
    | 'primary2'
    | 'primary3'
    | 'primary4'
    | 'primary5'
    | 'primary6'
    | 'primary7'
    | 'primary8'
    | 'primary9'
    | 'primary10'

export type ThemePrimaryShades = Record<PrimaryShadeKey, string>

/**
 * 主题色选项接口
 */
export interface ThemeColorOption {
  /** i18n key（如 theme.colors.blue） */
  labelKey: string
  value: string
  // 主色 6，用于列表和当前主题色圆点展示
  primary: string
  // 完整主色阶，用于注入 ConfigProvider 主题变量
  primaryShades: ThemePrimaryShades
}

/**
 * 主题类型
 */
export type ThemeMode = 'light' | 'dark'

/**
 * 主题状态接口
 */
export interface ThemeState {
  theme: ThemeMode
  followSystem: boolean
  hasUserSet: boolean
  currentThemeColor: ThemeColorOption
  themeVars: ConfigProviderThemeVars
}

/**
 * 预定义的主题色选项
 */
// 迈金 VI V1.5 第 31 页，色阶仅用于组件交互态。
export const themeColorOptions: ThemeColorOption[] = [
  {
    labelKey: 'theme.colors.orange',
    value: 'orange',
    primary: '#DE491D',
    primaryShades: {
      primary1: '#FEF8F6',
      primary2: '#FCEDE8',
      primary3: '#F7D2C6',
      primary4: '#EEA48E',
      primary5: '#E56D4A',
      primary6: '#DE491D',
      primary7: '#C8421A',
      primary8: '#B23A17',
      primary9: '#902F13',
      primary10: '#6F240E',
    },
  },
]
