import path from 'node:path'
import { defineConfig, type UserConfigExport } from '@tarojs/cli'
import devConfig from './dev'
import prodConfig from './prod'

export default defineConfig<'webpack5'>(async (merge) => {
  const baseConfig: UserConfigExport<'webpack5'> = {
    projectName: 'ai-quiz-client',
    date: '2026-11-29',
    alias: {
      '@': path.resolve(__dirname, '..', 'src'),
    },
    // 原型为 375px 宽设计稿：1px 代码 = 2rpx
    designWidth: 375,
    deviceRatio: {
      375: 2,
      640: 1.17,
      750: 1,
      828: 0.905,
    },
    sourceRoot: 'src',
    // 不同端输出到独立目录，避免 H5 构建覆盖小程序产物
    outputRoot: `dist/${process.env.TARO_ENV}`,
    plugins: [],
    defineConstants: {},
    copy: {
      patterns: [],
      options: {},
    },
    framework: 'react',
    // 关闭依赖预打包：避免小程序端 prebundle 产物未注册导致页面空白
    compiler: {
      type: 'webpack5',
      prebundle: {
        enable: false,
      },
    },
    mini: {
      // 小程序端禁止图片转 base64，全部输出为文件，避免 image src 数据量过大
      imageUrlLoaderOption: {
        // Taro 的 limit 语义：true 表示不内联，全部输出为图片文件
        limit: true,
      },
      postcss: {
        pxtransform: {
          enable: true,
          config: {},
        },
        cssModules: {
          enable: false,
          config: {
            namingPattern: 'module',
            generateScopedName: '[name]__[local]___[hash:base64:5]',
          },
        },
      },
    },
    h5: {
      publicPath: '/',
      staticDirectory: 'static',
      postcss: {
        pxtransform: {
          enable: true,
          config: {
            // 桌面端需要把 html 根字号固定为 px，避免被转成 rem 后产生循环
            selectorBlackList: ['html'],
          },
        },
        autoprefixer: {
          enable: true,
          config: {},
        },
        cssModules: {
          enable: false,
          config: {
            namingPattern: 'module',
            generateScopedName: '[name]__[local]___[hash:base64:5]',
          },
        },
      },
      devServer: {
        port: 10086,
        client: {
          overlay: false,
        },
        proxy: {
          '/api': {
            target: 'http://127.0.0.1:8000',
            changeOrigin: true,
          },
        },
      },
    },
  }

  if (process.env.NODE_ENV === 'development') {
    return merge({}, baseConfig, devConfig)
  }
  return merge({}, baseConfig, prodConfig)
})
