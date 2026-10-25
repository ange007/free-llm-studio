// The fixture's program: the build suite has a binary to make, for linux or (cross-built) for windows.
package main

import (
	"fmt"

	"rigfixture"
)

func main() {
	fmt.Println(rigfixture.Add(2, 3))
}
