import Taro from '@tarojs/taro'

/**
 * 运行环境判断。
 * Taro 的 process.env.TARO_ENV 在部分 H5 dev 配置下不会注入，
 * 这里统一用 Taro.getEnv()，两端运行时都可靠。
 */
export const IS_H5 = Taro.getEnv() === Taro.ENV_TYPE.WEB

/**
 * H5 走 devServer 的 /api 代理；微信小程序开发时直连本机后端。
 * 上线前改成你的 HTTPS 域名（并配置 request 合法域名）。
 */
export const API_BASE = IS_H5 ? '' : 'http://127.0.0.1:8000'
