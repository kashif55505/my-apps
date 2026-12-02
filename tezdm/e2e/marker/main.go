// marker: a tiny program used by the end-to-end test. When TezDM's Open button
// starts it, it writes "<its own name>.ran" next to itself, which proves that
// Open really launched the downloaded .exe.
package main

import (
	"os"
	"strings"
	"time"
)

func main() {
	exe, err := os.Executable()
	if err != nil {
		os.Exit(1)
	}
	os.WriteFile(exe+".ran", []byte(time.Now().Format(time.RFC3339)+" "+strings.Join(os.Args[1:], " ")), 0o644)
}
