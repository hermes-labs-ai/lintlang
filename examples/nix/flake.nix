{
  description = "Run the released LintLang scanner in a Nix environment";

  inputs.nixpkgs.url = "github:nixos/nixpkgs/nixpkgs-unstable";

  outputs = { nixpkgs, ... }:
    let
      systems = [ "x86_64-linux" "aarch64-linux" "aarch64-darwin" ];
    in {
      packages = nixpkgs.lib.genAttrs systems (system:
        let
          pkgs = nixpkgs.legacyPackages.${system};
          python = pkgs.python3Packages;
        in {
          lintlang = python.buildPythonApplication rec {
            pname = "lintlang";
            version = "0.10.0";
            format = "wheel";

            src = pkgs.fetchPypi {
              inherit pname version format;
              dist = "py3";
              python = "py3";
              hash = "sha256-08rMcWaiTY5EmpunYaOfQ6+ujqV3fbmjsCJ8eKA5/Ww=";
            };

            dependencies = [ python.pyyaml ];
            meta = {
              license = pkgs.lib.licenses.asl20;
              mainProgram = "lintlang";
            };
          };
        });
    };
}
