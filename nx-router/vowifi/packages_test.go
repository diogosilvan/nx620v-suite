package vowifi

import (
	"errors"
	"os"
	"path/filepath"
	"testing"
)

func exists(s *Service, parts ...string) bool {
	return isFile(filepath.Join(append([]string{s.dir}, parts...)...))
}

func TestOnePackageBothPaths(t *testing.T) {
	s, _, _ := newTest(t, false)
	serve(t, s, pack(t, nil))
	if e := install(t, s, PartPhone); e != "" {
		t.Fatal(e)
	}
	st := s.Status(t.Context(), "pt")
	if st["mode"] != viaVolte || st["volte_ready"] != true || st["wifi_ready"] != true || st["outdated"] != false || s.SMSStored() {
		t.Fatal(st)
	}
	if _, err := s.Configure(t.Context(), "pt", on(true)); err != nil {
		t.Fatal(err)
	}
	wait(t, "VoLTE", func() bool { return line(t, s)["state"] == "registered" && len(programs(t, s)) == 2 })
	if _, err := s.Configure(t.Context(), "pt", via(viaWifi)); err != nil {
		t.Fatal(err)
	}
	wait(t, "VoWiFi", func() bool { return line(t, s)["state"] == "registered" && len(programs(t, s)) == 3 })
	var u UserError
	if _, err := s.Remove(t.Context(), "pt", PartWifi, false); !errors.As(err, &u) || !s.wifiReady() || line(t, s)["state"] != "registered" {
		t.Fatal("um aplicativo antigo removeu o componente inteiro", err)
	}
	if _, err := s.Install(t.Context(), "pt", "outro", true); !errors.As(err, &u) {
		t.Fatal(err)
	}
}

// O que os paineis anteriores instalaram continua servindo ate a atualizacao, que nao deixa nada para tras.
func TestUpdateFromSeparatePrograms(t *testing.T) {
	for name, wifi := range map[string]string{"0.1, tudo junto": "bin", "0.2, dois pacotes": "wifi", "0.2, so o VoLTE": ""} {
		t.Run(name, func(t *testing.T) {
			s, _, _ := newTest(t, false)
			files := []string{filepath.Join("bin", phoneBin), filepath.Join("bin", volteBin), filepath.Join("bin", "VERSION")}
			if wifi != "" {
				files = append(files, filepath.Join(wifi, engineBin), filepath.Join(wifi, bridgeBin))
			}
			for _, f := range files {
				p := filepath.Join(s.dir, f)
				if err := os.MkdirAll(filepath.Dir(p), 0o700); err != nil {
					t.Fatal(err)
				}
				if err := os.WriteFile(p, []byte("0.2.2"), 0o700); err != nil {
					t.Fatal(err)
				}
			}
			if st := s.Status(t.Context(), "pt"); st["wifi_ready"] != (wifi != "") || st["volte_ready"] != true || st["outdated"] != true {
				t.Fatal(st)
			}
			if _, err := s.Configure(t.Context(), "pt", on(true)); err != nil {
				t.Fatal(err)
			}
			wait(t, "linha com os programas antigos", func() bool { return line(t, s)["state"] == "registered" })
			s.pkg = pkg{"http://127.0.0.1:1/", "errado"}
			if e := install(t, s, PartPhone); e == "" || s.single() || s.installed() != "0.2.2" || line(t, s)["state"] != "registered" {
				t.Fatal("um download ruim mexeu no que estava instalado", e)
			}
			serve(t, s, pack(t, nil))
			if e := install(t, s, PartPhone); e != "" {
				t.Fatal(e)
			}
			if !exists(s, "bin", allBin) || exists(s, "bin", phoneBin) || !s.wifiReady() || s.outdated() {
				t.Fatal("a atualizacao nao trocou os programas")
			}
			if left, _ := os.ReadDir(s.dir); len(left) != 1 {
				t.Fatal("sobrou algo", left)
			}
			wait(t, "linha com o programa novo", func() bool { return line(t, s)["state"] == "registered" })
		})
	}
}
