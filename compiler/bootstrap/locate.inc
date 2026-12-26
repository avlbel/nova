        if (p.f_kind == 5 && p.f_detail) {
            S_Header head = heads->data[i];
            if (p.f_detail > 2 || !head.f_body || p.f_at < head.f_body ||
                p.f_at >= head.f_end || p.f_at >= tokens->len)
                return refusal("B4_INTERNAL", "location", NULL);
            return refusal("B4_PROFILE", p.f_detail == 1 ? "statement_shape" : "statement_check",
                           &tokens->data[p.f_at]);
        }
