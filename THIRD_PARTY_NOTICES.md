# Third-party components

| Component | Pinned version | License declared upstream |
|---|---|---|
| [cgltf](https://github.com/jkuhlmann/cgltf/tree/v1.15) | 1.15 | MIT |
| [meshoptimizer](https://github.com/zeux/meshoptimizer/tree/v1.3) | 1.3 | MIT |
| [JSON for Modern C++](https://github.com/nlohmann/json/tree/v3.12.0) | 3.12.0 with vcpkg port revision 2 | MIT |

The local extension ZIP includes the verbatim notices from the installed vcpkg ports. Blender is an external host and is distributed separately. The project manifest marks this ZIP for private development. Production distribution, project licensing and the full SBOM remain open decisions.

The optional v13 renderer experiment uses Three.js 0.180.0 (MIT) and puppeteer-core 24.32.0 (Apache-2.0) outside the production package. Public reference renderings in the report derive from TextureTransformTest (© 2018 Microsoft, CC0) and TextureTransformMultiTest (© 2020 Analytical Graphics, Inc., Ed Mackey, CC BY 4.0). [Attribution, modifications and license links](progress/v13/code-review/reproduce.md)

The optional v14 rendering study uses Babylon.js and babylonjs-loaders 8.38.0 under Apache-2.0, with puppeteer-core 24.32.0. It runs locally on synthetic fixtures. [Upstream license](https://github.com/BabylonJS/Babylon.js/blob/8.38.0/license.md)
