// Package rigfixture is a go pack's red fixture: its unit suite is red, the test named in pack.toml [fixture] fails.
package rigfixture

// Add adds two numbers.
func Add(a, b int) int {
	return a + b
}
