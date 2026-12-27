// For the techmap pass of Yosys: a register with an asynchronous reset becomes one that begins with the value that the reset
// gives, and the reset goes away. So the first cycle of the circuit is the first one after the reset.
module \$_DFF_PN0_ (input D, C, R, output Q);
  (* init = 1'b0 *) wire q;
  \$_DFF_P_ register (.D(D), .C(C), .Q(q));
  assign Q = q;
endmodule

module \$_DFF_PN1_ (input D, C, R, output Q);
  (* init = 1'b1 *) wire q;
  \$_DFF_P_ register (.D(D), .C(C), .Q(q));
  assign Q = q;
endmodule

module \$_DFFE_PN0P_ (input D, C, E, R, output Q);
  (* init = 1'b0 *) wire q;
  \$_DFFE_PP_ register (.D(D), .C(C), .E(E), .Q(q));
  assign Q = q;
endmodule

module \$_DFFE_PN1P_ (input D, C, E, R, output Q);
  (* init = 1'b1 *) wire q;
  \$_DFFE_PP_ register (.D(D), .C(C), .E(E), .Q(q));
  assign Q = q;
endmodule
