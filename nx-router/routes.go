package main

import (
	"encoding/json"
	"fmt"
	"io"
	"math"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"strconv"
	"strings"
	"time"
)

type handler func(r *http.Request) (any, error)

type notFound string

func (n notFound) Error() string { return string(n) }

type toggle struct {
	On *bool `json:"enabled"`
}

// decode le o corpo e exige os campos indicados: um campo ausente nunca vira zero em silencio.
func decode(r *http.Request, v any, required ...string) error {
	b, err := io.ReadAll(r.Body)
	if err != nil {
		return badRequest("Pedido inválido.")
	}
	var m map[string]json.RawMessage
	if json.Unmarshal(b, &m) != nil || json.Unmarshal(b, v) != nil {
		return badRequest("Pedido inválido.")
	}
	for _, k := range required {
		if x, ok := m[k]; !ok || string(x) == "null" {
			return bad("Falta o campo '%s'.", k)
		}
	}
	return nil
}

func query(r *http.Request, k, def string) string {
	if q := r.URL.Query(); q.Has(k) {
		return q.Get(k)
	}
	return def
}

func queryInt(r *http.Request, k string, def int) (int, error) {
	v := query(r, k, "")
	if v == "" {
		return def, nil
	}
	n, err := strconv.Atoi(v)
	if err != nil {
		return 0, bad("Valor inválido em '%s'.", k)
	}
	return n, nil
}

func queryBool(r *http.Request, k string, def bool) (bool, error) {
	v := query(r, k, "")
	if v == "" {
		return def, nil
	}
	b, err := strconv.ParseBool(v)
	if err != nil {
		return false, bad("Valor inválido em '%s'.", k)
	}
	return b, nil
}

func raw(s string, err error) (any, error)  { return M{"raw": s}, err }
func resp(s string, err error) (any, error) { return M{"resp": s}, err }

var reNotFile = regexp.MustCompile(`[^A-Za-z0-9_.-]`)

func (s *Server) onUbus(topic, line string) {
	s.broadcast(toJSON(M{"type": "ubus", "event": M{"ts": unixNow(time.Now()), "topic": topic, "raw": line}}), "eng")
	s.sl.OnUbus(topic, line)
}

func (s *Server) routes(mux *http.ServeMux) {
	at := func(p string, h handler) {
		mux.HandleFunc(p, s.guard(func(w http.ResponseWriter, r *http.Request) {
			v, err := h(r)
			if nf, ok := err.(notFound); ok {
				fail(w, http.StatusNotFound, string(nf))
				return
			}
			if err != nil {
				failErr(w, err)
				return
			}
			reply(w, 200, v)
		}))
	}
	// act: depois de uma alteracao, a proxima leitura sai na hora.
	act := func(p string, h handler) {
		at(p, func(r *http.Request) (any, error) {
			v, err := h(r)
			s.modem.refresh(false, false, strings.Contains(p, "/wifi/") || strings.Contains(p, "boot-profile"))
			s.poke()
			return v, err
		})
	}
	m, sys, wifi, esim := s.modem, s.sys, s.wifi, s.esim

	// Reinicio
	at("GET /api/boot-profile/status", func(r *http.Request) (any, error) { return s.rebootPrompt(), nil })
	act("POST /api/boot-profile/apply", func(r *http.Request) (any, error) {
		var q struct{ Keys *[]string }
		if err := decode(r, &q); err != nil {
			return nil, err
		}
		return s.applySaved(q.Keys)
	})
	act("POST /api/boot-profile/dismiss", func(r *http.Request) (any, error) {
		err := s.dismissBoot()
		return M{"ok": err == nil, "reboot_prompt": s.rebootPrompt()}, err
	})

	// eSIM
	at("GET /api/esim/info", func(r *http.Request) (any, error) { return esim.Info() })
	act("POST /api/esim/enable", func(r *http.Request) (any, error) {
		q := struct{ Iccid, Reset string }{Reset: "cfun0"}
		if err := decode(r, &q, "iccid"); err != nil {
			return nil, err
		}
		v, err := esim.Enable(q.Iccid, q.Reset)
		m.refresh(true, true, false)
		return v, err
	})
	act("POST /api/esim/delete", func(r *http.Request) (any, error) {
		var q struct{ Iccid, Confirm string }
		if err := decode(r, &q, "iccid", "confirm"); err != nil {
			return nil, err
		}
		return esim.Delete(q.Iccid, q.Confirm)
	})
	at("POST /api/esim/nickname", func(r *http.Request) (any, error) {
		var q struct{ Iccid, Nickname string }
		if err := decode(r, &q, "iccid"); err != nil {
			return nil, err
		}
		return esim.Nickname(q.Iccid, q.Nickname)
	})
	at("GET /api/esim/lpac", func(r *http.Request) (any, error) {
		return M{"version": "", "supported": true, "installed": true}, nil
	})
	at("GET /api/esim/notifications", func(r *http.Request) (any, error) { return esim.Notifications() })
	at("GET /api/esim/job", func(r *http.Request) (any, error) { return M{"job": esim.Job()}, nil })
	at("POST /api/esim/notifications/send", func(r *http.Request) (any, error) {
		var q struct{ Seqs []int }
		if err := decode(r, &q, "seqs"); err != nil {
			return nil, err
		}
		j, err := esim.Send(q.Seqs)
		return M{"job": j}, err
	})
	at("POST /api/esim/download", func(r *http.Request) (any, error) {
		q := struct {
			Code, Confirm string
			SendIMEI      bool `json:"send_imei"`
		}{}
		if err := decode(r, &q, "code"); err != nil {
			return nil, err
		}
		j, err := esim.Download(q.Code, q.Confirm, q.SendIMEI)
		return M{"job": j}, err
	})
	at("POST /api/esim/download/decision", func(r *http.Request) (any, error) {
		var q struct{ Accept bool }
		if err := decode(r, &q, "accept"); err != nil {
			return nil, err
		}
		j, err := esim.Decide(q.Accept)
		return M{"job": j}, err
	})

	// Radio
	act("POST /api/radio/lock-earfcn", func(r *http.Request) (any, error) {
		rat := "4g"
		q := earfcnReq{Rat: 7, Mode: 3, RatMode: &rat, Cycle: true}
		if err := decode(r, &q, "earfcn"); err != nil {
			return nil, err
		}
		return m.lockEarfcn(q)
	})
	act("POST /api/radio/lock-5g", func(r *http.Request) (any, error) {
		q := struct {
			Enable             bool
			Nrarfcn, Pci, Band *int
			Scs                int
		}{Enable: true, Scs: 30}
		if err := decode(r, &q); err != nil {
			return nil, err
		}
		dry := func(oid, op string, f Fields) (M, error) { return nil, nil }
		if _, err := set5gLock(dry, q.Enable, q.Nrarfcn, q.Pci, q.Band, q.Scs); err != nil {
			return nil, err // valida antes de remover a trava 4G
		}
		var clear any
		if q.Enable {
			o, err := m.at("AT+EMMCHLCK=0")
			if err == nil && isErr(o) {
				err = fmt.Errorf("Falha ao limpar lock LTE antes do lock 5G: %s", o)
			}
			if err != nil {
				return nil, err
			}
			clear = o
		}
		v, err := set5gLock(s.api.DM, q.Enable, q.Nrarfcn, q.Pci, q.Band, q.Scs)
		if err == nil && clear != nil {
			v["lte_lock_clear"] = clear
		}
		return v, err
	})
	act("POST /api/radio/lock-bands", func(r *http.Request) (any, error) {
		q := bandsReq{Cycle: true}
		if err := decode(r, &q); err != nil {
			return nil, err
		}
		return m.lockBands(q)
	})
	act("POST /api/radio/unlock", func(r *http.Request) (any, error) {
		q := struct {
			Rat   string `json:"target_rat"`
			Bands bool   `json:"restore_bands"`
		}{Bands: true}
		if err := decode(r, &q); err != nil {
			return nil, err
		}
		return m.unlockAll(s.api, q.Rat, q.Bands, true)
	})
	act("POST /api/radio/rat", func(r *http.Request) (any, error) {
		q := struct {
			Mode    string
			Persist bool `json:"persist_web"`
			Cycle   bool
		}{Cycle: true}
		if err := decode(r, &q, "mode"); err != nil {
			return nil, err
		}
		return m.setRat(s.api, q.Mode, q.Persist, q.Cycle)
	})
	act("POST /api/radio/5g-opt", func(r *http.Request) (any, error) {
		c, err := queryBool(r, "cycle", false)
		if err != nil {
			return nil, err
		}
		return m.set5gOpt(query(r, "opt", ""), c)
	})
	act("POST /api/radio/5g-sa", func(r *http.Request) (any, error) {
		q := struct{ Enabled, Cycle bool }{Cycle: true}
		if err := decode(r, &q, "enabled"); err != nil {
			return nil, err
		}
		return m.set5gSA(q.Enabled, q.Cycle)
	})
	act("POST /api/radio/epratl", func(r *http.Request) (any, error) {
		on, err := queryBool(r, "enable", false)
		if err != nil {
			return nil, err
		}
		var rat *int
		if query(r, "rat", "") != "" {
			n, err := queryInt(r, "rat", 0)
			if err != nil {
				return nil, err
			}
			rat = &n
		}
		return resp(m.setEpratl(on, rat))
	})
	act("POST /api/radio/mimo", func(r *http.Request) (any, error) {
		var q struct{ Tech, Mode string }
		if err := decode(r, &q, "tech", "mode"); err != nil {
			return nil, err
		}
		v, err := m.setMimo(q.Tech, q.Mode)
		if err == nil && strings.EqualFold(strings.TrimSpace(q.Tech), "4g") {
			keep := ""
			if strings.EqualFold(strings.TrimSpace(q.Mode), "2x2") {
				keep = "2x2"
			}
			err = s.store.Set(map[string]string{"boot_mimo_4g": keep})
		}
		return v, err
	})
	at("GET /api/radio/rf-perf", func(r *http.Request) (any, error) { return m.rfPerf() })
	act("POST /api/radio/rf-perf", func(r *http.Request) (any, error) {
		q := struct {
			Preset      string
			Blocks      map[string]bool
			Renegotiate bool
		}{Renegotiate: true}
		if err := decode(r, &q); err != nil {
			return nil, err
		}
		if q.Preset == "max" || q.Preset == "default" {
			q.Blocks = map[string]bool{}
			for _, b := range rfBlocks {
				q.Blocks[b.id] = q.Preset == "max"
			}
		} else if q.Blocks == nil {
			return nil, bad("Informe 'preset' ('max' ou 'default') ou 'blocks'.")
		}
		v, err := m.applyRfPerf(q.Blocks, q.Renegotiate)
		if err == nil && boolean(v["ok"]) {
			on := []string{}
			for id, b := range v["blocks"].(M) {
				if boolean(b.(M)["active"]) {
					on = append(on, id)
				}
			}
			slices.Sort(on)
			err = s.store.Set(map[string]string{"boot_rf_perf_blocks": strings.Join(on, ",")})
		}
		return v, err
	})
	act("POST /api/radio/fast-dormancy", func(r *http.Request) (any, error) { return m.setDormancy(query(r, "param", "")) })
	act("POST /api/radio/plmn", func(r *http.Request) (any, error) {
		q := struct {
			Mode, Plmn string
			Rat        int
		}{"auto", "", 7}
		if err := decode(r, &q); err != nil {
			return nil, err
		}
		return resp(m.setPLMN(q.Mode, q.Plmn, q.Rat))
	})
	act("POST /api/radio/cycle", func(r *http.Request) (any, error) {
		o, err := m.atBatch([]string{"AT+CFUN=4", "AT+CFUN=1"}, map[int]float64{0: 1.5}, batchTime)
		return M{"resp": o}, err
	})
	act("POST /api/radio/scan-bands", func(r *http.Request) (any, error) {
		var l []int
		for _, x := range regexp.MustCompile(`\d+`).FindAllString(query(r, "bands", "1,3,7,28"), -1) {
			if !inRange(atoi(x), 1, 64) {
				return nil, bad("Informe ao menos uma banda LTE válida (1-64).")
			}
			l = append(l, atoi(x))
		}
		d, err := strconv.ParseFloat(query(r, "dwell", "4.5"), 64)
		if err != nil || math.IsNaN(d) || math.IsInf(d, 0) {
			return nil, bad("Parâmetro dwell inválido.")
		}
		v, err := m.scanBands(l, max(2, min(12, d)))
		return M{"results": v}, err
	})
	at("GET /api/radio/scan-operators", func(r *http.Request) (any, error) { return raw(m.atWait("AT+COPS=?", time.Minute)) })
	at("GET /api/radio/apn-ia", func(r *http.Request) (any, error) { return raw(m.apnIA()) })
	act("POST /api/radio/apn-ia", func(r *http.Request) (any, error) {
		q := struct {
			Apn  string
			Pdp  int `json:"pdp_type"`
			Roam int `json:"roaming_type"`
		}{"", 1, 1}
		if err := decode(r, &q, "apn"); err != nil {
			return nil, err
		}
		return raw(m.setApnIA(q.Apn, q.Pdp, q.Roam))
	})

	// Predefinicoes
	list := func() M { return M{"presets": s.store.Get().Presets} }
	byID := func(r *http.Request) int { return atoi(r.PathValue("id")) }
	at("GET /api/presets", func(r *http.Request) (any, error) { return list(), nil })
	at("POST /api/presets", func(r *http.Request) (any, error) {
		var q struct {
			Name, Description string
			Config            M
		}
		if err := decode(r, &q, "name", "config"); err != nil {
			return nil, err
		}
		if q.Name = strings.TrimSpace(q.Name); q.Name == "" {
			return nil, bad("Nome do preset não pode ser vazio.")
		}
		p := Preset{1, q.Name, q.Description, q.Config, unixNow(time.Now())}
		full := false
		err := s.store.Update(func(c *Config) {
			for i, x := range c.Presets {
				if strings.EqualFold(x.Name, p.Name) {
					p.ID, c.Presets[i] = x.ID, Preset{x.ID, p.Name, p.Desc, p.Config, p.Created}
					return
				}
				p.ID = max(p.ID, x.ID+1)
			}
			if full = len(c.Presets) >= 100; !full {
				c.Presets = append(c.Presets, p)
			}
		})
		if full {
			err = bad("Limite de 100 predefinições atingido.")
		}
		o := list()
		o["id"] = p.ID
		return o, err
	})
	at("DELETE /api/presets/{id}", func(r *http.Request) (any, error) {
		found := false
		err := s.store.Update(func(c *Config) {
			c.Presets = slices.DeleteFunc(c.Presets, func(p Preset) bool { found = found || p.ID == byID(r); return p.ID == byID(r) })
		})
		if err == nil && !found {
			err = notFound("Preset não encontrado.")
		}
		return list(), err
	})
	act("POST /api/presets/{id}/apply", func(r *http.Request) (any, error) {
		for _, p := range s.store.Get().Presets {
			if p.ID == byID(r) {
				return m.applyPreset(s.api, p.Config)
			}
		}
		return nil, notFound("Preset não encontrado.")
	})

	// SIM, SMS, voz
	at("GET /api/sim/info", func(r *http.Request) (any, error) { return m.simInfo() })
	at("GET /api/sim/ef", func(r *http.Request) (any, error) {
		id := query(r, "file_id", "6F7B")
		o, err := m.simEF(id)
		return M{"file_id": id, "raw": o}, err
	})
	at("GET /api/sms/list", func(r *http.Request) (any, error) {
		box, err := queryInt(r, "box", 0)
		if err != nil {
			return nil, err
		}
		o, err := m.smsList(box)
		return M{"box": box, "raw": o}, err
	})
	at("POST /api/sms/send", func(r *http.Request) (any, error) {
		var q struct{ Number, Text string }
		if err := decode(r, &q, "number", "text"); err != nil {
			return nil, err
		}
		return raw(m.smsSend(q.Number, q.Text))
	})
	at("POST /api/ussd/send", func(r *http.Request) (any, error) { return raw(m.ussd(query(r, "code", ""))) })
	at("POST /api/voice", func(r *http.Request) (any, error) {
		var q struct{ Action, Param string }
		if err := decode(r, &q, "action"); err != nil {
			return nil, err
		}
		return raw(m.voice(q.Action, q.Param))
	})
	at("GET /api/gnss/test", func(r *http.Request) (any, error) { return raw(m.gnss()) })

	// Engenharia
	at("GET /api/eng/ubus", func(r *http.Request) (any, error) {
		run, ev := s.ubus.State()
		return M{"running": run, "events": ev}, nil
	})
	at("POST /api/eng/tr181", func(r *http.Request) (any, error) {
		q := struct {
			OID, Operation string
			Data           M
		}{Operation: "go"}
		if err := decode(r, &q, "oid"); err != nil {
			return nil, err
		}
		f := Fields{}
		for k, v := range q.Data {
			f = append(f, Field{k, v})
		}
		slices.SortFunc(f, func(a, b Field) int { return strings.Compare(a.K, b.K) })
		return s.api.DM(q.OID, q.Operation, f)
	})

	// Ventoinha
	at("GET /api/fan/status", func(r *http.Request) (any, error) { return s.fan.Status(), nil })
	act("POST /api/fan/config", func(r *http.Request) (any, error) {
		var q fanReq
		if err := decode(r, &q, "mode"); err != nil {
			return nil, err
		}
		return s.fan.setMode(q)
	})
	act("POST /api/fan/boot-reapply", func(r *http.Request) (any, error) {
		var q toggle
		if err := decode(r, &q, "enabled"); err != nil {
			return nil, err
		}
		f, err := s.fan.setBoot(*q.On)
		return M{"fan": f, "boot_all": s.bootAll()}, err
	})

	// Wi-Fi
	at("GET /api/wifi/state", func(r *http.Request) (any, error) { return wifi.State() })
	act("POST /api/wifi/radio", func(r *http.Request) (any, error) {
		var q struct {
			Stack   string
			Updates M
		}
		if err := decode(r, &q, "stack", "updates"); err != nil {
			return nil, err
		}
		return wifi.SetRadio(q.Stack, q.Updates)
	})
	act("POST /api/wifi/ssid", func(r *http.Request) (any, error) {
		var q ssidReq
		if err := decode(r, &q, "iface"); err != nil {
			return nil, err
		}
		return wifi.SetSSID(q)
	})
	at("POST /api/wifi/iwpriv", func(r *http.Request) (any, error) {
		var q struct{ Iface, Param, Value string }
		if err := decode(r, &q, "iface", "param", "value"); err != nil {
			return nil, err
		}
		return wifi.Iwpriv(q.Iface, q.Param, q.Value)
	})
	act("POST /api/wifi/txpower-live", func(r *http.Request) (any, error) {
		var q struct {
			Iface   string
			Percent int
		}
		if err := decode(r, &q, "iface", "percent"); err != nil {
			return nil, err
		}
		return wifi.TxPower(q.Iface, q.Percent)
	})
	at("POST /api/wifi/survey", func(r *http.Request) (any, error) { return wifi.Survey(query(r, "iface", "ra0")) })
	act("POST /api/wifi/force-160", func(r *http.Request) (any, error) {
		q := struct {
			Channel   int
			Guard     bool `json:"enable_guard"`
			Calibrate bool `json:"calibrate_base2"`
			Force     bool `json:"force_reprime"`
		}{36, true, true, false}
		if err := decode(r, &q); err != nil {
			return nil, err
		}
		return wifi.Apply160(q.Channel, q.Guard, "manual", q.Calibrate, q.Force)
	})
	act("POST /api/wifi/revert-160-ram", func(r *http.Request) (any, error) {
		if _, err := wifi.SetGuard(false, nil); err != nil {
			return nil, err
		}
		v, err := wifi.Restore()
		if err == nil {
			v["guard"] = wifi.Guard()
		}
		return v, err
	})
	act("POST /api/wifi/guard-160", func(r *http.Request) (any, error) {
		var q struct {
			toggle
			Channel *int
		}
		if err := decode(r, &q, "enabled"); err != nil {
			return nil, err
		}
		return wifi.SetGuard(*q.On, q.Channel)
	})
	at("POST /api/wifi/diagnostic", func(r *http.Request) (any, error) {
		var q diagReq
		if err := decode(r, &q); err != nil {
			return nil, err
		}
		return wifi.Diagnostic(q)
	})

	// Hardware
	at("GET /api/hw/leds", func(r *http.Request) (any, error) { l, err := m.leds(); return M{"leds": l}, err })
	at("POST /api/hw/leds", func(r *http.Request) (any, error) {
		var q struct {
			Name       string
			Brightness *int
			Trigger    *string
		}
		if err := decode(r, &q, "name"); err != nil {
			return nil, err
		}
		return m.setLED(q.Name, q.Brightness, q.Trigger)
	})
	act("POST /api/hw/mobiledog", func(r *http.Request) (any, error) { return m.mobiledog(query(r, "action", "")) })
	at("GET /api/hw/hwnat", func(r *http.Request) (any, error) { return raw(m.hwnat(query(r, "view", "binded"))) })
	at("GET /api/hw/interfaces", func(r *http.Request) (any, error) { return raw(m.run("/sbin/ifconfig -a 2>&1", 20)) })
	at("GET /api/hw/wifi", func(r *http.Request) (any, error) {
		o, err := M{}, error(nil)
		s.api.Session(func(dm dmFunc) {
			get := func(oid string) []M {
				var v M
				if err == nil {
					v, err = dm(oid, "gl", Fields{{"stack", stack0}})
				}
				return dataList(v)
			}
			rad, adt := get("DEV2_WIFI_RADIO"), get(oid5Adt)
			syncRadios(rad, adt)
			o["radios"], o["ssids"], o["clients"] = rad, get("DEV2_WIFI_SSID"), get("DEV2_WIFI_ASSOC_DEV")
		})
		return o, err
	})
	at("POST /api/hw/ssh-renew", func(r *http.Request) (any, error) {
		b, err := queryBool(r, "restart", false)
		if err != nil {
			return nil, err
		}
		return ensureSSH(s.api, b, m.sleep)
	})
	mux.HandleFunc("GET /api/hw/pcap", s.guard(s.capture))

	// Sistema
	at("GET /api/suites/overview", func(r *http.Request) (any, error) { return sys.overview() })
	act("POST /api/suites/cpu-governor", func(r *http.Request) (any, error) {
		var q struct{ Governor string }
		if err := decode(r, &q, "governor"); err != nil {
			return nil, err
		}
		return sys.setGovernor(q.Governor)
	})
	act("POST /api/suites/hwnat", func(r *http.Request) (any, error) {
		var q toggle
		if err := decode(r, &q, "enabled"); err != nil {
			return nil, err
		}
		return sys.setHwnat(*q.On)
	})
	act("POST /api/suites/switch", func(r *http.Request) (any, error) {
		var q switchReq
		if err := decode(r, &q); err != nil {
			return nil, err
		}
		return sys.setSwitch(q)
	})
	at("POST /api/suites/wan-cfg", func(r *http.Request) (any, error) {
		var q struct{ Updates M }
		if err := decode(r, &q, "updates"); err != nil {
			return nil, err
		}
		return sys.updateWan(q.Updates)
	})
	at("GET /api/suites/pdn", func(r *http.Request) (any, error) { return sys.pdnStatus() })
	at("POST /api/suites/pdn", func(r *http.Request) (any, error) {
		q := struct {
			Action, Apn string
			Type        int `json:"ip_type"`
		}{"", "zap.vivo.com.br", 1}
		if err := decode(r, &q, "action"); err != nil {
			return nil, err
		}
		return sys.pdnAction(q.Action, q.Apn, q.Type)
	})
	at("POST /api/suites/cemode", func(r *http.Request) (any, error) {
		n, err := queryInt(r, "mode", -1)
		if err != nil {
			return nil, err
		}
		return sys.setCemode(n)
	})
	at("POST /api/suites/cli", func(r *http.Request) (any, error) {
		var q struct{ Suite, Args string }
		if err := decode(r, &q, "suite"); err != nil {
			return nil, err
		}
		return sys.cli(q.Suite, q.Args)
	})
	at("POST /api/suites/diag", func(r *http.Request) (any, error) {
		q := struct {
			Tool, Target, Iface string
			Count               int
		}{Count: 4}
		if err := decode(r, &q, "tool", "target"); err != nil {
			return nil, err
		}
		return sys.diag(q.Tool, q.Target, q.Iface, q.Count)
	})
	at("GET /api/suites/logs", func(r *http.Request) (any, error) {
		n, err := queryInt(r, "lines", 80)
		if err != nil {
			return nil, err
		}
		return sys.logs(query(r, "source", "dmesg"), n, query(r, "filt", ""))
	})
	act("POST /api/suites/power", func(r *http.Request) (any, error) {
		var q struct{ Action string }
		if err := decode(r, &q, "action"); err != nil {
			return nil, err
		}
		return sys.power(q.Action)
	})
	at("GET /api/suites/diag-stream", func(r *http.Request) (any, error) { return sys.diagStatus() })
	at("POST /api/suites/diag-stream", func(r *http.Request) (any, error) {
		q := struct {
			Enabled bool
			Port    int
		}{Port: 10001}
		if err := decode(r, &q, "enabled"); err != nil {
			return nil, err
		}
		return sys.setDiag(q.Enabled, q.Port)
	})
	at("GET /api/suites/privacy", func(r *http.Request) (any, error) { return sys.privacy() })
	act("POST /api/suites/privacy/disable", func(r *http.Request) (any, error) { return sys.privacyOff() })
	act("POST /api/suites/privacy/revert", func(r *http.Request) (any, error) { return sys.privacyRevert() })
	at("GET /api/suites/boot-reapply", func(r *http.Request) (any, error) { return sys.bootStatus(), nil })
	act("POST /api/suites/boot-reapply", func(r *http.Request) (any, error) {
		var q toggle
		if err := decode(r, &q, "enabled"); err != nil {
			return nil, err
		}
		o, err := sys.setBoot(*q.On)
		o["boot_all"] = s.bootAll()
		return o, err
	})
	act("POST /api/suites/boot-reapply/run", func(r *http.Request) (any, error) { return sys.applyBoot() })
	at("GET /api/suites/boot-all", func(r *http.Request) (any, error) { return s.guards(nil), nil })
	act("POST /api/suites/boot-all", func(r *http.Request) (any, error) {
		var q toggle
		err := decode(r, &q, "enabled")
		if err == nil {
			_, err = sys.setBoot(*q.On)
		}
		if err == nil {
			_, err = wifi.SetGuard(*q.On, nil)
		}
		if err == nil {
			_, err = s.fan.setBoot(*q.On)
		}
		if err != nil {
			return nil, err
		}
		return s.guards(M{"enabled": *q.On}), nil
	})
	act("POST /api/suites/revert-all", func(r *http.Request) (any, error) { return s.revertAll(), nil })

	// Starlink
	act("POST /api/starlink/activate", func(r *http.Request) (any, error) {
		q := slCfg{3425, "72435", "zap.vivo.com.br", true, false, true, true, true}
		if err := decode(r, &q); err != nil {
			return nil, err
		}
		return s.sl.Activate(q)
	})
	act("POST /api/starlink/restore", func(r *http.Request) (any, error) { return s.sl.Restore(query(r, "target_rat", "5g")) })
	at("GET /api/starlink/status", func(r *http.Request) (any, error) {
		return M{"status": s.sl.Status(), "passes": s.sl.Passes()}, nil
	})
	at("POST /api/starlink/trigger-pdn", func(r *http.Request) (any, error) {
		o, err := m.triggerPDN(query(r, "apn", "zap.vivo.com.br"), 1)
		return M{"output": o}, err
	})

	// Gravacoes
	recs := func(extra M) M {
		o := M{"recording_session_id": s.rec.Recording(), "sessions": s.rec.List(100, 0)}
		for k, v := range extra {
			o[k] = v
		}
		return o
	}
	at("GET /api/sessions", func(r *http.Request) (any, error) { return recs(nil), nil })
	act("POST /api/sessions/start", func(r *http.Request) (any, error) {
		id, err := s.rec.Start(query(r, "name", "Sessão RF"))
		return recs(M{"session_id": id}), err
	})
	at("POST /api/sessions/stop", func(r *http.Request) (any, error) { s.rec.Stop(); return recs(nil), nil })
	at("DELETE /api/sessions/{id}", func(r *http.Request) (any, error) {
		if !s.rec.Delete(byID(r)) {
			return nil, notFound("Sessão não encontrada.")
		}
		return recs(M{"deleted": true}), nil
	})
	mux.HandleFunc("GET /api/sessions/{id}/export", s.guard(s.export))
}

func attach(w http.ResponseWriter, kind, name string) {
	w.Header().Set("Content-Type", kind)
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("Content-Disposition", `attachment; filename="`+name+`"`)
}

func (s *Server) export(w http.ResponseWriter, r *http.Request) {
	id, kind := atoi(r.PathValue("id")), strings.ToLower(query(r, "fmt", "csv"))
	if kind != "csv" && kind != "jsonl" {
		fail(w, http.StatusBadRequest, "Formato de exportação inválido (use 'csv' ou 'jsonl').")
		return
	}
	f, err := s.rec.Open(id)
	if err != nil {
		fail(w, http.StatusNotFound, "Sessão não encontrada.")
		return
	}
	defer f.Close()
	name := fmt.Sprintf("session_%d.%s", id, kind)
	if kind == "csv" {
		attach(w, "text/csv; charset=utf-8", name)
		_ = writeCSV(w, f)
		return
	}
	attach(w, "application/x-ndjson", name)
	_, _ = io.Copy(w, f)
}

func (s *Server) capture(w http.ResponseWriter, r *http.Request) {
	secs, err := queryInt(r, "duration", 10)
	if err != nil || !inRange(secs, 1, 60) {
		fail(w, http.StatusBadRequest, "Duração inválida (1 a 60 s).")
		return
	}
	ifc := strings.TrimSpace(query(r, "interface", ""))
	if ifc == "" {
		s.mu.Lock()
		var t struct {
			WAN string `json:"wan_iface"`
		}
		_ = json.Unmarshal(s.last, &t)
		s.mu.Unlock()
		ifc = or(t.WAN, "ccmni2")
	}
	name := "nx_cap_" + randHex() + ".pcap"
	file := filepath.ToSlash(filepath.Join(s.tmp, name))
	script, err := pcapScript(ifc, secs, query(r, "bpf", ""), file)
	if err != nil {
		failErr(w, err)
		return
	}
	defer os.Remove(file)
	if _, err = s.pcap.Run(script, time.Duration(secs+25)*time.Second); err != nil {
		failErr(w, err)
		return
	}
	f, err := os.Open(file)
	if err != nil {
		fail(w, http.StatusBadGateway, "Nenhum pacote capturado ou o tcpdump falhou.")
		return
	}
	defer f.Close()
	attach(w, "application/vnd.tcpdump.pcap", fmt.Sprintf("nx620v_%s_%d.pcap", reNotFile.ReplaceAllString(ifc, "_"), time.Now().Unix()))
	_, _ = io.Copy(w, f)
}
